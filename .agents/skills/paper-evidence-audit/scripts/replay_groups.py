#!/usr/bin/env python3
"""Read-only replay of grouped observations against a saved JSON panel."""
import argparse
import ast
import csv
from decimal import Decimal, localcontext
import io
import json
from pathlib import Path
import sys

from claim_links import unique
from evidence_sources import eligible, local, read, digest


def named_agg(code):
    """Read one literal frame.groupby(key).agg(out=('field', 'mean')) plan."""
    plans = []
    for node in ast.walk(ast.parse(code.decode("utf-8-sig"))):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "agg"
        ):
            continue
        group = node.func.value
        if not (
            isinstance(group, ast.Call)
            and isinstance(group.func, ast.Attribute)
            and group.func.attr == "groupby"
            and isinstance(group.func.value, ast.Name)
            and len(group.args) == 1
            and isinstance(group.args[0], ast.Constant)
            and isinstance(group.args[0].value, str)
            and not group.keywords
            and not node.args
            and node.keywords
        ):
            raise ValueError("unsupported groupby pipeline")
        fields = {}
        for item in node.keywords:
            pair = item.value
            if not (
                item.arg
                and isinstance(pair, ast.Tuple)
                and len(pair.elts) == 2
                and all(isinstance(x, ast.Constant) and isinstance(x.value, str) for x in pair.elts)
                and pair.elts[1].value in {"sum", "mean", "count"}
                and item.arg not in fields
            ):
                raise ValueError("nonliteral or unsupported aggregation")
            fields[item.arg] = tuple(x.value for x in pair.elts)
        plans.append((group.args[0].value, fields, node.lineno))
    if len(plans) != 1:
        raise ValueError("expected one unambiguous named aggregation")
    return plans[0]


def observations(path, raw):
    text = raw.decode("utf-8-sig")
    if path.suffix.lower() == ".jsonl":
        for line in io.StringIO(text):
            yield json.loads(line, parse_float=Decimal, object_pairs_hook=unique)
    elif path.suffix.lower() in {".csv", ".tsv"}:
        reader = csv.reader(
            io.StringIO(text, newline=""),
            delimiter="\t" if path.suffix.lower() == ".tsv" else ",",
            strict=True,
        )
        header = next(reader, [])
        if not all(header) or len(header) != len(set(header)):
            raise ValueError("invalid header")
        for row in reader:
            if len(row) != len(header):
                raise ValueError("malformed row")
            yield dict(zip(header, row))
    else:
        raise ValueError("expected csv, tsv or jsonl observations")


def number(value):
    x = Decimal(str(value))
    if not x.is_finite() or abs(x.adjusted()) > 40 or len(x.as_tuple().digits) > 36:
        raise ValueError("invalid observation")
    return x


def replay(root, rows, summary, script=None, op=None):
    source = local(root, rows)
    raw = read(source, 32 * 1024 * 1024)
    saved = read(local(root, summary), 2 * 1024 * 1024)
    panel = json.loads(saved.decode("utf-8-sig"), object_pairs_hook=unique, parse_float=Decimal)
    if (
        not isinstance(panel, dict)
        or not 1 <= len(panel) <= 512
        or not all(k.strip() and isinstance(v, dict) and v for k, v in panel.items())
    ):
        raise ValueError("expected nonempty group to metric mapping")
    keys = next(iter(panel.values())).keys()
    if len(keys) > 128 or any(v.keys() != keys for v in panel.values()):
        raise ValueError("incomplete panel")
    provenance = dict(rows_sha256=digest(raw), summary_sha256=digest(saved))
    if script:
        if op:
            raise ValueError("choose script or operation")
        code = read(local(root, script), 256 * 1024)
        by, fields, line = named_agg(code)
        if fields.keys() != keys:
            raise ValueError("aggregation does not match panel")
        provenance.update(script_sha256=digest(code), line=line, basis="named_agg_hypothesis")
    else:
        if op not in {"mean", "sum"}:
            raise ValueError("specify the operation from the protocol")
        fields = {key: (key, op) for key in keys}
        by = None
        provenance.update(basis="specified_operation")
    # Choose a group column by exact label coverage, never by agreement with totals.
    candidates = None
    for i, row in enumerate(observations(source, raw), 1):
        if i > 200000 or not isinstance(row, dict) or not eligible(row, False):
            raise ValueError(f"invalid or excluded observation at record {i}")
        if candidates is None:
            candidates = {
                k: set() for k in ([by] if by else row) if k not in [v[0] for v in fields.values()]
            }
        for k in list(candidates):
            if not isinstance(row.get(k), str) or row[k] not in panel:
                del candidates[k]
            else:
                candidates[k].add(row[k])
    valid = [k for k, v in (candidates or {}).items() if v == panel.keys()]
    if len(valid) != 1:
        raise ValueError("missing or ambiguous group coverage")
    by = valid[0]
    checks = []
    with localcontext() as ctx:
        ctx.prec = 128
        totals = {k: dict.fromkeys(fields, Decimal(0)) for k in panel}
        counts = dict.fromkeys(panel, 0)
        for row in observations(source, raw):
            group = row[by]
            counts[group] += 1
            for key, (column, method) in fields.items():
                if column not in row or row[column] in ("", None):
                    raise ValueError("missing metric observation")
                value = number(row[column])
                totals[group][key] += 1 if method == "count" else value
        for group, values in totals.items():
            for k, total in values.items():
                column, method = fields[k]
                value = total / counts[group] if method == "mean" else total
                stored = number(panel[group][k])
                checks.append(
                    dict(
                        group=group,
                        metric=k,
                        column=column,
                        op=method,
                        n=counts[group],
                        calculated=str(value),
                        stored=str(stored),
                        status=(
                            "agrees"
                            if abs(value - stored) <= Decimal("1e-12") * max(1, abs(value))
                            else "disagrees"
                        ),
                    )
                )
    return dict(group_column=by, checks=checks, **provenance)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path.cwd())
    p.add_argument("--rows", required=True)
    p.add_argument("--summary", required=True)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--script")
    group.add_argument("--op", choices=("mean", "sum"))
    a = p.parse_args()
    try:
        result = replay(a.root.resolve(strict=True), a.rows, a.summary, a.script, a.op)
        print(json.dumps(result, indent=2))
        return int(any(c["status"] != "agrees" for c in result["checks"]))
    except (
        SyntaxError,
        OSError,
        ValueError,
        TypeError,
        ArithmeticError,
        RecursionError,
        csv.Error,
    ) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
