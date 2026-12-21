"""Recover hypotheses from local Python result constructors without executing them."""

import ast
from aggregate_proof import Aggregates
import json
from collections import defaultdict
from itertools import islice
from pathlib import Path
import re

from evidence_sources import digest, local, read


def record(node):
    if isinstance(node, ast.Dict) and all(
        isinstance(k, ast.Constant) and isinstance(k.value, str) for k in node.keys
    ):
        entries = [(k.value, v) for k, v in zip(node.keys, node.values)]
    elif (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "dict"
        and not node.args
    ):
        entries = [(k.arg, k.value) for k in node.keywords]
    else:
        return {}
    if (
        len(entries) > 100
        or len(dict(entries)) != len(entries)
        or any(not k or not k.isidentifier() for k, _ in entries)
    ):
        return {}
    return dict(entries)


def reference(node):
    if isinstance(node, ast.Name):
        return node.id
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "len"
        and not node.keywords
        and len(node.args) == 1
        and isinstance(node.args[0], ast.Name)
    ):
        return "len(" + node.args[0].id + ")"
    return None


def parse_expr(node, aliases, depth=0):
    if depth > 6:
        raise ValueError
    key = reference(node)
    if key in aliases and len(aliases[key]) == 1:
        return aliases[key][0]
    if isinstance(node, ast.Constant) and type(node.value) is int and node.value in (1, 2, 100):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in (ast.Add, ast.Sub, ast.Div, ast.Mult):
        return [
            {ast.Add: "+", ast.Sub: "-", ast.Div: "/", ast.Mult: "*"}[type(node.op)],
            parse_expr(node.left, aliases, depth + 1),
            parse_expr(node.right, aliases, depth + 1),
        ]
    raise ValueError


def operands(expr):
    if isinstance(expr, list):
        yield from operands(expr[1])
        yield from operands(expr[2])
    elif isinstance(expr, str):
        yield expr


def evaluate(expr, values):
    from decimal import Decimal

    if isinstance(expr, str):
        return values[expr]
    if isinstance(expr, int):
        return Decimal(expr)
    op, left, right = expr
    a, b = evaluate(left, values), evaluate(right, values)
    if op == "+":
        return a + b
    if op == "-":
        return a - b
    if op == "*":
        return a * b
    if op == "/" and b > 0:
        return a / b
    raise ValueError("unsupported expression or nonpositive denominator")


def formulas(tree):
    for node in ast.walk(tree):
        fields = record(node)
        aliases = defaultdict(list)
        for name, value in fields.items():
            key = reference(value)
            if key:
                aliases[key].append(name)
        for target, value in fields.items():
            conditional = isinstance(value, ast.IfExp)
            branch = value.body if conditional else value
            if not isinstance(branch, ast.BinOp):
                continue
            try:
                expr = parse_expr(branch, aliases)
                if conditional:
                    # Only a numeric denominator guard. Never assume a fallback value.
                    if expr[0] != "/" or parse_expr(value.test, aliases) != expr[2]:
                        continue
            except ValueError:
                continue
            inputs = sorted(set(operands(expr)))
            if inputs and target not in inputs:
                yield target, expr, inputs, branch.lineno, conditional


def recover(root, records, sources, issues):
    """Only use a result's own project. Competing scripts remain unresolved."""
    aggregates = Aggregates()
    paths = set()
    allowed = {}
    for name in sources:
        parent = Path(name).parent
        folders = [parent]
        if "runs" in parent.parts:
            experiment = Path(*parent.parts[: parent.parts.index("runs")])
            folders.append(experiment / "code")
            if experiment.parent.name == "experiments":
                folders.append(experiment.parent.parent / "design")
        allowed[name] = set(folders)
        for directory in folders:
            if directory not in paths and len(paths) < 16:
                paths.add(directory)
    if len(set().union(*allowed.values())) > len(paths):
        issues.append("formula folder limit reached")
    index = defaultdict(lambda: defaultdict(set))
    budget = 32
    for folder in sorted(paths):
        base = root / folder
        if not base.is_dir() or base.is_symlink() or any(p.is_symlink() for p in base.parents):
            continue
        candidates = []
        try:
            listing = base.iterdir()
            entries = list(islice(listing, 2001))
        except OSError as exc:
            issues.append(f"{folder}: scripts unavailable ({type(exc).__name__})")
            continue
        for i, path in enumerate(entries):
            if i >= 2000:
                issues.append(f"{folder}: script listing incomplete")
                break
            if re.fullmatch(r"[A-Za-z_][\w.-]{0,120}\.py", path.name) and not path.is_symlink():
                candidates.append(path)
        for path in sorted(candidates):
            if budget <= 0:
                issues.append("formula script limit reached")
                break
            budget -= 1
            rel = str(path.relative_to(root))
            try:
                raw = read(local(root, rel), 256 * 1024)
                sha = digest(raw)
                tree = ast.parse(raw.decode("utf-8-sig"))
                aggregates.read(tree, record, path.relative_to(root), sha)
                for target, expr, inputs, line, guard in formulas(tree):
                    if len(index[target]) < 64:
                        index[target][json.dumps(expr), tuple(inputs), guard].add((rel, line, sha))
                    else:
                        index[target][None].add((rel, line, sha))
            except (SyntaxError, UnicodeError, RecursionError, ValueError, OSError) as exc:
                issues.append(f"{rel}: static formulas unavailable ({type(exc).__name__})")
    fields = defaultdict(set)
    for src, ptr, _, _ in records:
        fields[src].add(ptr)
    for src, names in fields.items():
        aggregates.bind(src, sources[src], allowed[src], names, issues)
        plans = sources[src].setdefault("calculations", [])
        fixed = {p["target"]: p for p in plans}
        for ptr in sorted(names):
            parent, _, name = ptr.rpartition("/")
            if name not in index or (ptr in fixed and fixed[ptr]["basis"] == "declared"):
                continue
            if len(plans) >= 1000:
                issues.append(f"{src}: formula plan limit reached")
                break
            matches = []
            for key, refs in index[name].items():
                if key is None:
                    continue
                refs = {ref for ref in refs if Path(ref[0]).parent in allowed[src]}
                if not refs:
                    continue
                expr, keys, guard = key
                inputs = [parent + "/" + k for k in keys]
                if all(item in names for item in inputs):
                    matches.append(
                        dict(
                            target=ptr,
                            weights=[],
                            basis="script_hypothesis",
                            op="expression",
                            expression=json.loads(expr),
                            inputs=inputs,
                            guarded=guard,
                            scripts=[
                                dict(path=p, line=n, sha256=h) for p, n, h in sorted(refs)[:8]
                            ],
                        )
                    )
            if ptr in fixed and matches:
                # Surface competing constructions instead of silently endorsing
                # a familiar field name when the implementation differs.
                guess = fixed[ptr]
                symbol = {"difference": "-", "ratio": "/"}.get(guess["op"])
                standard = [symbol] + [p.rsplit("/", 1)[1] for p in guess["inputs"]]
                if symbol and len(matches) == 1 and matches[0]["expression"] == standard:
                    guess["scripts"] = matches[0]["scripts"]
                    continue
                guess.update(op="ambiguous_script", basis="conflicting_hypotheses")
                continue
            if len(matches) > 1 or None in index[name]:
                plans.append(
                    dict(
                        target=ptr,
                        weights=[],
                        basis="script_hypothesis",
                        op="ambiguous_script",
                        inputs=[],
                    )
                )
            elif matches:
                plans.extend(matches)
