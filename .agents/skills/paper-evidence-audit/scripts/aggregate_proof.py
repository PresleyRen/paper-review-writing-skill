"""Bounded aggregate hypotheses from Python syntax. Never execute the input."""

import ast
from collections import defaultdict


def call(expr):
    if not isinstance(expr, ast.Call) or len(expr.args) != 1 or expr.keywords:
        return None
    if isinstance(expr.func, ast.Name):
        return expr.func.id
    if (
        isinstance(expr.func, ast.Attribute)
        and isinstance(expr.func.value, ast.Name)
        and expr.func.value.id in {"numpy", "np", "statistics"}
    ):
        return expr.func.attr


def reduction(expr):
    if call(expr) == "float":
        expr = expr.args[0]
    op = call(expr)
    if op not in {"mean", "sum"}:
        return
    seq = expr.args[0]
    if not isinstance(seq, (ast.ListComp, ast.GeneratorExp)) or len(seq.generators) != 1:
        return
    g = seq.generators[0]
    v = seq.elt
    if (
        not isinstance(g.target, ast.Name)
        or not isinstance(g.iter, ast.Name)
        or g.ifs
        or g.is_async
        or not isinstance(v, ast.Subscript)
        or not isinstance(v.value, ast.Name)
        or v.value.id != g.target.id
        or not isinstance(v.slice, ast.Constant)
        or not isinstance(v.slice.value, str)
        or not v.slice.value.isidentifier()
    ):
        return
    return op, g.iter.id, v.slice.value


def infer(fields):
    sums = defaultdict(list)
    lengths = defaultdict(list)
    bindings = defaultdict(list)
    for k, v in fields.items():
        if isinstance(v, ast.Name):
            bindings[v.id].append(k)
        if call(v) == "len" and isinstance(v.args[0], ast.Name):
            lengths[v.args[0].id].append(k)
        spec = reduction(v)
        if spec and spec[0] == "sum":
            sums[spec[1:]].append(k)
    for target, v in fields.items():
        spec = reduction(v)
        if not spec:
            continue
        op, seq, metric = spec
        if len(bindings[seq]) == 1:
            yield target, (op, bindings[seq][0], metric), v.lineno
        elif op == "mean" and len(sums[seq, metric]) == len(lengths[seq]) == 1:
            yield target, ("ratio", sums[seq, metric][0], lengths[seq][0]), v.lineno


def assignment(node):
    """A subscript alias to the same mapping, not two coincident metrics."""
    if not isinstance(node, ast.Assign) or len(node.targets) != 1:
        return
    a, b = node.targets[0], node.value
    if (
        isinstance(a, ast.Subscript)
        and isinstance(b, ast.Subscript)
        and isinstance(a.value, ast.Name)
        and isinstance(b.value, ast.Name)
        and a.value.id == b.value.id
        and isinstance(a.slice, ast.Constant)
        and isinstance(a.slice.value, str)
    ):
        if isinstance(b.slice, ast.Constant) and isinstance(b.slice.value, str):
            return a.slice.value, b.slice.value, False
        if isinstance(b.slice, ast.JoinedStr) and len(b.slice.values) == 2:
            pre, expr = b.slice.values
            if (
                isinstance(pre, ast.Constant)
                and isinstance(pre.value, str)
                and pre.value
                and isinstance(expr, ast.FormattedValue)
            ):
                return a.slice.value, pre.value, True


class Aggregates:
    def __init__(self):
        self.specs = defaultdict(list)
        self.aliases = defaultdict(list)

    def read(self, tree, record, path, sha):
        for node in ast.walk(tree):
            alias = assignment(node)
            if alias:
                key, name, prefix = alias
                self.aliases[key].append((name, prefix, path, node.lineno, sha))
            if not isinstance(node, (ast.Dict, ast.Call)):
                continue
            for target, spec, line in infer(record(node)):
                self.specs[target].append((spec, path, line, sha))

    def bind(self, src, meta, allowed, names, issues):
        panels = meta.pop("panels", {})

        def ref(path, n, sha):
            return dict(path=str(path), line=n, sha256=sha)

        for ptr, original in panels.get("choices", {}).items():
            eligible = [
                (k, p, ref(f, n, h))
                for k, p, f, n, h in self.aliases[ptr.split("/")[-1]]
                if f.parent in allowed
            ]
            key = original.split("/")[-1]
            if len(eligible) == 1:
                label, prefix, where = eligible[0]
                if key.startswith(label) if prefix else key == label:
                    meta.setdefault("selection", {})[ptr] = dict(
                        pointer=original, script=where, basis="alias_and_equal_record"
                    )
        if not self.specs:
            return
        plans = meta.setdefault("calculations", [])
        fixed = {p["target"]: p for p in plans}
        for target in sorted(names):
            parent, _, leaf = target.rpartition("/")
            if leaf not in self.specs or fixed.get(target, {}).get("basis") == "declared":
                continue
            if len(plans) >= 1000:
                issues.append(f"{src}: aggregate plan limit reached")
                break
            if len(self.specs[leaf]) > 64:
                if not issues or issues[-1] != f"{src}: aggregate candidates exceed limit":
                    issues.append(f"{src}: aggregate candidates exceed limit")
                continue
            hypotheses = defaultdict(list)
            for (op, a, b), f, line, h in self.specs[leaf]:
                if f.parent not in allowed:
                    continue
                root = parent + "/" + a
                if op == "ratio":
                    inputs = (root, parent + "/" + b)
                    if not all(x in names for x in inputs):
                        continue
                else:
                    size = panels.get("sizes", {}).get(root)
                    if not size:
                        continue
                    inputs = tuple(f"{root}/{i}/{b}" for i in range(size))
                if target not in inputs:
                    hypotheses[op, inputs].append(ref(f, line, h))
            if not hypotheses:
                continue
            prior = fixed.get(target)
            if prior:
                if (prior["op"], tuple(prior["inputs"])) not in hypotheses or len(hypotheses) > 1:
                    prior.update(op="ambiguous_script", basis="conflicting_hypotheses")
                continue
            if len(hypotheses) > 1:
                plans.append(
                    dict(
                        target=target,
                        op="ambiguous_script",
                        basis="script_hypothesis",
                        inputs=[],
                        weights=[],
                    )
                )
                continue
            (op, inputs), refs = next(iter(hypotheses.items()))
            plan = dict(
                target=target,
                op=op,
                basis="aggregate_script_hypothesis",
                inputs=list(inputs),
                weights=[],
                scripts=refs[:8],
            )
            flags = panels.get("flags", {})
            if op in {"sum", "mean"} and all(x in flags for x in inputs):
                plan["boolean_inputs"] = [flags[x] for x in inputs]
            plans.append(plan)
