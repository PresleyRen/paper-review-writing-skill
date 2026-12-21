"""Evidence roles, explicit lineage and local arithmetic. Never execute study code."""

from __future__ import annotations
from collections import defaultdict
from decimal import Decimal, localcontext, ROUND_HALF_UP
import re

from table_schema import key


def metadata(obj):
    """Store only declared parent digests, never follow a path supplied by a result."""
    if not isinstance(obj, dict):
        return {}
    result = {}
    for k in ("source_sha256", "input_sha256", "parent_sha256", "derived_from_sha256"):
        if k not in obj:
            continue
        value = obj.get(k)
        if isinstance(value, str):
            value = {k: value}
        if isinstance(value, dict) and len(value) <= 64:
            for h in value.values():
                if isinstance(h, str) and re.fullmatch("[0-9a-fA-F]{64}", h):
                    result.setdefault("parent_hashes", []).append([k, h.lower()])
                else:
                    result.setdefault("invalid", []).append(k)
        else:
            result.setdefault("invalid", []).append(k)
    if obj.get("source_role") in ("aggregate", "run", "audit", "recomputation", "fold", "derived"):
        result["role"] = obj["source_role"]
    inputs = obj.get("inputs")
    if (
        isinstance(inputs, dict)
        and 0 < len(inputs) <= 64
        and all(isinstance(h, str) and re.fullmatch("[0-9a-fA-F]{64}", h) for h in inputs.values())
    ):
        for h in inputs.values():
            result.setdefault("parent_hashes", []).append(["inputs", h.lower()])
    gates = obj.get("gates")
    if isinstance(gates, dict):
        result["gates"] = {
            k: v
            for k, v in list(gates.items())[:64]
            if type(v) is bool and re.fullmatch(r"[\w.-]{1,90}", k)
        }
    return result


def connect(sources):
    index = defaultdict(list)
    for name, info in sources.items():
        index[info["sha256"]].append(name)
    for name, info in sources.items():
        meta = info.get("lineage", {})
        parents = [
            dict(field=k, locations=[], status="invalid", count=0) for k in meta.get("invalid", [])
        ]
        for field, sha in meta.get("parent_hashes", []):
            refs = [r for r in index.get(sha, ()) if r != name]
            parents.append(
                dict(
                    field=field,
                    sha256=sha,
                    locations=refs[:8],
                    count=len(refs),
                    status="unique" if len(refs) == 1 else "multiple" if refs else "unresolved",
                )
            )
        role = meta.get("role")
        if not role:
            if re.search(
                r"(?:^|[/:._-])(?:audit|recomputed|recheck|replication|复算)(?:$|[/._-])",
                name,
                re.I,
            ):
                role = "audit"
            elif re.search(r"summary|aggregate", name, re.I):
                role = "aggregate"
            elif "/runs/" in name or ":runs/" in name:
                role = "run"
            else:
                role = "unknown"
        info["lineage"] = dict(
            role=role,
            role_basis="declared" if "role" in meta else "path_hint",
            parents=parents,
            gates=meta.get("gates", {}),
        )


def context_score(loc, ptr, info, document):
    """Break compatible ties using explicit fold, arm and source-role context."""
    if "table" not in loc:
        return (0,) * 5
    parts = ptr.strip("/").lower().split("/")
    row = loc["row"].strip("* $").lower()
    header = loc["header"].lower()
    role = info["lineage"]["role"]
    audited = role in ("audit", "recomputation") or "recomputed" in parts
    wants_audit = bool(re.search(r"(?:independent|replication|audit|复算|复核)", document, re.I))
    fold_header = re.search(r"\bfold\b|split|分折|划分", loc["row_header"], re.I)
    folded = bool(fold_header and key(row) and key(row) in {key(t) for t in parts[:-1]})
    # A row-level denominator has priority over repetitions under methods.
    shared = bool(
        folded
        and re.search("分母|denominator", header, re.I)
        and key(parts[-2]) == key(row)
        and re.search("families|total|denominator|count", parts[-1])
    )
    arm = bool(
        folded and any(len(t) >= 2 and t in parts[:-1] for t in re.findall(r"[a-z0-9_-]+", header))
    )
    panel = bool(re.search(r"等权|overall|pooled|aggregate", header, re.I) and "overall" in parts)
    specific = 0
    if re.fullmatch(r"count|number|数量", header):
        # Distinguish counts from e.g. largest connected component sizes.
        specific = int(any(t in ("counts", "totals") for t in parts[:-1]))
        if "joint" in row and "joint" in parts[-1]:
            specific += 1
        if re.search("non.null", row) and "nonnull" in parts[-1]:
            specific += 1
    preference = 0
    if folded or panel:
        if audited:
            preference = 1 if wants_audit else -1
        elif role == "run":
            preference = 0 if wants_audit else 1
    return (int(folded), int(arm), int(shared), specific, preference)


def trace_alternatives(ranked, sources):
    """Record matching fields separately. Agreement alone is not ancestry."""
    if not ranked:
        return
    for _, link in ranked:
        origin = link["source"]
        meta = sources[origin]["lineage"]
        link["source_role"] = meta["role"]
        link["parent_matches"] = sum(p["status"] == "unique" for p in meta["parents"])
    top = max(row[0] for row in ranked)
    winners = [r for score, r in ranked if score == top]
    if len(winners) != 1:
        return
    best = winners[0]
    peers = []
    for _, other in ranked:
        if other is best or other["source"] == best["source"]:
            continue
        if best["pointer"].split("/")[-1] != other["pointer"].split("/")[-1]:
            continue
        if Decimal(best["source_value"]) != Decimal(other["source_value"]):
            continue
        linked = any(
            p["locations"] == [best["source"]]
            for p in sources[other["source"]]["lineage"]["parents"]
        )
        peers.append(
            dict(
                source=other["source"],
                pointer=other["pointer"],
                role=other["source_role"],
                relation="declared_input_hash" if linked else "same_value_only",
            )
        )
    if peers:
        best["related"] = peers[:8]


def arithmetic(op, values, weights=None):
    """Recompute a restricted operation using decimal inputs in original units."""
    if not values or not all(x.is_finite() for x in values):
        raise ValueError("missing or nonfinite observations")
    if op == "sum":
        return sum(values)
    if op == "mean":
        return sum(values) / len(values)
    if op == "weighted_mean":
        if (
            not weights
            or len(weights) != len(values)
            or any(not x.is_finite() or x < 0 for x in weights)
            or not sum(weights)
        ):
            raise ValueError("invalid weights")
        return sum(x * w for x, w in zip(values, weights)) / sum(weights)
    if op.startswith("binary_") and len(values) == 4:
        if any(x < 0 or x != x.to_integral_value() for x in values):
            raise ValueError("expected a matrix of counts")
        tn, fp, fn, tp = values
        if op == "binary_accuracy":
            return (tp + tn) / sum(values)
        if op == "binary_macro_f1":
            return tp / (2 * tp + fp + fn) + tn / (2 * tn + fp + fn)
        if op == "binary_recall":
            return tp / (tp + fn)
        if op == "binary_fpr":
            return fp / (fp + tn)
    if len(values) != 2:
        raise ValueError("expected two operands")
    a, b = values
    if op == "difference":
        return a - b
    if op == "points":
        return (a - b) * 100
    if op == "ratio" and b > 0:
        return a / b
    if op == "relative_change" and b > 0:
        return (a - b) / b
    if op == "relative_reduction" and b > 0:
        return (b - a) / b
    raise ValueError("unknown formula or invalid denominator")


def recompute(records, sources):
    """Check complete structured groups. Never infer a formula from value agreement."""
    by_source = defaultdict(dict)
    checks = defaultdict(dict)
    for src, pointer, _, value in records:
        by_source[src][pointer] = value
    with localcontext() as ctx:
        ctx.prec = 128
        for src, fields in by_source.items():
            meta = sources[src]
            plans = meta.pop("calculations", [])
            for plan in plans:
                target = plan["target"]
                if target not in fields:
                    continue
                operands = plan["inputs"]
                weights = plan.get("weights", [])
                row = dict(plan, stored=str(fields[target]), source=src)
                try:
                    if plan["op"] == "invalid_declaration":
                        raise ValueError("invalid or conflicting declarations")
                    if plan["op"] == "ambiguous_script":
                        raise ValueError("conflicting script formulas")
                    if plan["basis"] == "aggregate_script_hypothesis":
                        # Boolean observations belong only to this calculation, never
                        # the general numeric search index.
                        if "boolean_inputs" in plan:
                            values = [Decimal(v) for v in plan["boolean_inputs"]]
                        else:
                            values = [fields[p] for p in operands]
                        if plan["op"] == "ratio":
                            row["input_values"] = list(map(str, values))
                        value = arithmetic(plan["op"], values)
                    elif plan["op"] == "expression" and plan["basis"] == "script_hypothesis":
                        from formula_recovery import evaluate

                        value = evaluate(
                            plan["expression"], {p.rsplit("/", 1)[1]: fields[p] for p in operands}
                        )
                    else:
                        value = arithmetic(
                            plan["op"], [fields[p] for p in operands], [fields[p] for p in weights]
                        )
                    # A recorded precision is part of the assertion. Automatic
                    # structural checks allow only small representation noise.
                    places = plan.get("places")
                    if places is not None:
                        ok = (
                            value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
                            == fields[target]
                        )
                    else:
                        ok = abs(value - fields[target]) <= Decimal("1e-12") * max(1, abs(value))
                    row.update(calculated=str(value), status="agrees" if ok else "disagrees")
                except (KeyError, ValueError, ArithmeticError) as exc:
                    row.update(status="unavailable", reason=str(exc))
                checks[src][target] = row
    return {src: dict(rows) for src, rows in checks.items()}


def plans(data):
    """Infer only bounded, fully enumerated identities, or read a literal declaration."""
    output = {}

    def add(target, op, inputs, basis="structure", weights=None, places=None):
        if not isinstance(inputs, list) or not inputs or len(inputs) > 512 or len(output) >= 1000:
            return
        if not isinstance(weights, list) and weights is not None:
            return
        weights = weights or []
        if len(weights) > 512 or not all(
            isinstance(p, str) and p.startswith("/") and len(p) < 512
            for p in [target, *inputs, *weights]
        ):
            return
        if target in inputs + weights or len(set(inputs)) != len(inputs):
            return
        if weights and op != "weighted_mean":
            return
        if places is not None and (type(places) != int or not 0 <= places <= 15):
            return
        output[target] = dict(
            target=target, op=op, inputs=inputs, weights=weights, basis=basis, places=places
        )

    if not isinstance(data, dict):
        return []

    def walk(obj, ptr, depth):
        if depth > 8 or len(output) >= 1000:
            return
        if isinstance(obj, list):
            for i, row in enumerate(obj):
                walk(row, ptr + "/" + str(i), depth + 1)
        if not isinstance(obj, dict):
            return
        matrix = obj.get("confusion_matrix")
        if (
            isinstance(matrix, list)
            and len(matrix) == 2
            and all(isinstance(row, list) and len(row) == 2 for row in matrix)
        ):
            operands = [f"{ptr}/confusion_matrix/{i}/{j}" for i in range(2) for j in range(2)]
            for target, op in (
                ("n", "sum"),
                ("accuracy", "binary_accuracy"),
                ("macro_f1", "binary_macro_f1"),
            ):
                if target in obj:
                    add(ptr + "/" + target, op, operands, basis="binary_counts_hypothesis")
            if obj.get("class_order") in (
                [0, 1],
                ["negative", "positive"],
                ["NO_CALL", "CALL"],
                ["unsupported", "supported"],
            ):
                for target, op in (
                    ("recall", "binary_recall"),
                    ("supported_recall", "binary_recall"),
                    ("false_accept_rate", "binary_fpr"),
                ):
                    if target in obj:
                        add(
                            ptr + "/" + target,
                            op,
                            operands,
                            basis="true_rows_predicted_columns_hypothesis",
                        )
        for values in ("streams", "fold_scores", "seed_scores", "values", "replicates"):
            items = obj.get(values)
            if "mean" in obj and isinstance(items, list) and 1 < len(items) <= 512:
                add(
                    ptr + "/mean",
                    "mean",
                    [ptr + "/" + values + "/" + str(i) for i in range(len(items))],
                )
                break
        for target, a, b in (
            ("rate", "successes", "total"),
            ("fraction", "numerator", "denominator"),
            ("row_complete_fraction", "complete_rows", "all_rows"),
            ("accuracy", "correct", "total"),
            ("delta", "treatment", "baseline"),
            ("relative_reduction", "treatment", "baseline"),
        ):
            if {target, a, b} <= obj.keys():
                add(
                    ptr + "/" + target,
                    {"delta": "difference", "relative_reduction": "relative_reduction"}.get(
                        target, "ratio"
                    ),
                    [ptr + "/" + a, ptr + "/" + b],
                )
        for k, v in obj.items():
            if isinstance(v, (dict, list)):
                walk(v, ptr + "/" + k.replace("~", "~0").replace("/", "~1"), depth + 1)

    walk(data, "", 0)
    panels = data.get("per_dataset")
    overall = data.get("overall")
    if isinstance(panels, dict) and 2 <= len(panels) <= 128 and isinstance(overall, dict):
        for m in overall:
            if "/" not in m and all(
                isinstance(row, dict)
                and isinstance(row.get(m), dict)
                and "mean" in row[m]
                and "~" not in k
                and "~" not in m
                and "/" not in k
                for k, row in panels.items()
            ):
                add(
                    "/overall/" + m,
                    "mean",
                    ["/per_dataset/" + k + "/" + m + "/mean" for k in panels],
                    basis="equal_dataset_hypothesis",
                )

    # Require every named dataset and metric; never silently drop a missing panel.
    def escape(k):
        return k.replace("~", "~0").replace("/", "~1")

    groups = data.get("by_source")
    macro = data.get("macro")
    if isinstance(groups, dict) and 2 <= len(groups) <= 128 and isinstance(macro, dict):
        for method, metrics in macro.items():
            if not isinstance(metrics, dict):
                continue
            for metric in metrics:
                suffix = "/" + escape(method) + "/" + escape(metric)
                add(
                    "/macro" + suffix,
                    "mean",
                    ["/by_source/" + escape(k) + suffix for k in groups],
                    "equal_source_hypothesis",
                )
    datasets = data.get("datasets")
    if isinstance(datasets, dict) and 2 <= len(datasets) <= 128:
        for name, summary in data.items():
            match = re.fullmatch(r"macro_([a-zA-Z0-9]+)_([a-zA-Z0-9_]+)", name)
            if not match or not isinstance(summary, dict):
                continue
            subset, metric = match.groups()
            for method in summary:
                suffix = f"/{subset}/methods/{escape(method)}/{metric}"
                add(
                    "/" + name + "/" + escape(method),
                    "mean",
                    ["/datasets/" + escape(k) + suffix for k in datasets],
                    "equal_dataset_hypothesis",
                )
    # Require a single, fully populated panel and additive count names.
    arrays = [
        (k, v)
        for k, v in data.items()
        if k in ("datasets", "groups", "shards", "folds")
        and isinstance(v, list)
        and 2 <= len(v) <= 512
        and all(isinstance(r, dict) for r in v)
    ]
    if len(arrays) == 1:
        panel, rows = arrays[0]
        for name in data:
            key = name.removeprefix("total_")
            if re.fullmatch(
                r"(?:[a-z]+_)*(?:n|count|requests|samples|calls|errors|successes)", key
            ) and all(key in r for r in rows):
                add(
                    "/" + name,
                    "sum",
                    [f"/{panel}/{i}/{key}" for i in range(len(rows))],
                    "additive_panel_hypothesis",
                )
    declared = data.get("aggregations")
    if isinstance(declared, list):
        from collections import Counter

        totals = Counter(
            d["target"]
            for d in declared
            if isinstance(d, dict) and isinstance(d.get("target"), str)
        )
        for d in declared[:128]:
            if isinstance(d, dict):
                target = d.get("target")
                if not isinstance(target, str):
                    continue
                output.pop(target, None)
                if totals[target] == 1 and isinstance(d.get("op"), str):
                    add(
                        target,
                        d["op"],
                        d.get("inputs"),
                        "declared",
                        d.get("weights"),
                        d.get("places"),
                    )
                if target not in output and target.startswith("/") and len(target) < 512:
                    # Never fall back to an inferred identity after a malformed declaration.
                    output[target] = dict(
                        target=target,
                        op="invalid_declaration",
                        inputs=[],
                        weights=[],
                        basis="declared",
                    )
    return list(output.values())
