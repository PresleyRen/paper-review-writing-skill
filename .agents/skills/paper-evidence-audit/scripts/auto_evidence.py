#!/usr/bin/env python3
"""Discover local result candidates for quantitative statements and table cells."""

from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP, localcontext
from itertools import chain
import json
import os
from pathlib import Path
import re
import sys

from claim_links import extract_text, locate_claims, parse_token
from evidence_sources import digest, discover, layout, local, read
from relations import sentences
from evidence_context import (
    binding,
    explicit_denominator,
    facets,
    group_links,
    threshold_families,
    selected_sources,
    subject_hint,
    primary_mapping,
    rate_role,
    role_match,
    mentions_version,
    prior_sentences,
    tags as metric_tags,
    versions,
)
from experiment_context import local_partition, profile, partitions, paired_label, numeric_role
from formula_recovery import recover
from evidence_index import FieldIndex
from lineage import connect, context_score, recompute, trace_alternatives
from panel_context import METRIC as PANEL_METRIC, panel_scale, resolve_panel
from table_context import narrow, separate_fraction
from table_schema import TableSchema, column_names, key as schema_key

SYNONYMS = {
    "development": "dev",
    "validation": "dev",
    "heldout": "test",
    "testing": "test",
    "auroc": "auc",
    "acc": "accuracy",
    "accs": "accuracy",
    "hits": "tp",
    "missed": "fn",
    "raw": "uncorrected",
    "absent": "without",
    "present": "with",
    "extra": "fp",
    "last": "final",
    "whole": "full",
    "aliases": "alias",
    "average": "mean",
    "fscore": "f1",
    "rec": "recall",
    "stddev": "std",
}
STOP = set(
    "the and per all a to of for from by in at using method methods score run testset "
    "number total value metric table results result metrics count data on across with model".split()
)


def words(text):
    text = text.replace("~1", "/")
    joined = set(re.findall(r"[a-z][a-z0-9]{2,}", text.lower())) - STOP
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    text = re.sub(r"held[- ]out", "heldout", text.lower())
    return {
        SYNONYMS.get(s, s)
        for s in re.findall(r"[a-z][a-z0-9]+|[\u4e00-\u9fff]+", text)
        if s not in STOP
    } | {SYNONYMS.get(s, s) for s in joined}


def cells(line, sep):
    line = line.strip().strip("|") if sep == "|" else line
    return [x.strip().rstrip("\\").strip() for x in re.split(r"(?<!\\)" + re.escape(sep), line)]


# Mask reference destinations and non-measurement identifiers without shifting columns.
NON_MEASURE = re.compile(
    r"\]\([^)\n]+\)|https?://[^\s)]+|(?<!\d)(?:[01]?\d|2[0-3]):[0-5]\d(?!\d)"
    r"|\b(?:trial|seed|fold|run|figure|fig\.?|table|section|version|appendix)\s*#?\s*\d+(?:\.\d+)*(?!\w)"
    r"|(?:新批|批次|编号为|第)\s*\d+(?=\s*(?:[，。,；;。]|轮|次|批|个|$))",
    re.I,
)


def occurrences(text, path, inherited=None):
    """Index cells without treating header digits as measurements."""
    headers, caption, title, table_id = [], "", "", ""
    if inherited:
        headers, caption, table_id = inherited
    previous = prior_sentences(text)
    meta = {}
    non_measure = {}
    percent_tables = set()
    lines = text.splitlines()
    for i, line in enumerate(lines, 1):
        clean = line.strip()
        if re.match(r"^(?:\*{0,2}Table\s+[\dIVX]+|\\caption\{|表\s*\d+)", clean, re.I):
            caption = clean
        if clean.startswith("#") or clean.startswith(r"\section"):
            title = clean
            caption = ""
        sep = "|" if clean.count("|") >= 2 else "&" if re.search(r"(?<!\\)&", clean) else None
        if not sep:
            if not clean or clean.startswith(r"\end{tabular"):
                headers, table_id = [], ""
            continue
        parts = cells(line, sep)
        if sep == "|" and all(re.fullmatch(r":?-+:?", x) for x in parts):
            meta[i] = None
            continue
        if not headers or len(parts) != len(headers):
            headers, table_id = parts, f"L{i}"
            prev = next((x for x in reversed(lines[max(0, i - 4) : i - 1]) if x.strip()), "")
            if re.search(r"(?:×|\\times|\*|乘)\s*100(?!\d)", prev):
                caption = prev
            if re.search(
                r"(?:各栏|各列|所有数值|表中数值)(?:均)?(?:为|表示)[^。；]{0,22}百分比[。.]?\s*$",
                prev,
            ):
                percent_tables.add(table_id)
            meta[i] = None
            continue
        meta[i] = (sep, headers, parts, table_id, caption or title)
    for token in extract_text(text, path):
        if token["kind"] not in ("number", "percentage"):
            continue
        i, col, raw = token["line"], token["column"], token["raw_token"]
        line = lines[i - 1]
        if (i in meta and meta[i] is None) or line.lstrip().startswith(
            ("#", "%", r"\label", r"\bibitem")
        ):
            continue
        if i not in non_measure:
            non_measure[i] = [m.span() for m in NON_MEASURE.finditer(line)]
        if any(a <= col - 1 < b for a, b in non_measure[i]):
            continue
        value, unit = parse_token(raw, line[col - 1 + len(raw) :])
        if abs(value.adjusted()) > 90 or value.as_tuple().exponent < -15:
            continue
        loc = dict(line=i, column=col, raw=raw)
        if i in meta:
            sep, heads, parts, table, caption = meta[i]
            idx = len(re.findall(r"(?<!\\)" + re.escape(sep), line[: col - 1]))
            if sep == "|" and line.strip().startswith("|"):
                idx -= 1
            if not 0 <= idx < len(heads):
                continue
            header = heads[idx]
            if unit == "number":
                _, unit = parse_token("1", " " + header)
                if "%" in header or "percent" in header.lower():
                    unit = "percent"
                if re.search(r"\bpp\b|percentage points?|百分点", header, re.I):
                    unit = "pp"
                if re.search(
                    r"\b(?:values|rates|scores)\s+(?:are|in)\s+percent(?:age)?s?\b",
                    caption,
                    re.I,
                ):
                    if (
                        re.search(r"\b(?:difference|delta|change|gain)\b", header, re.I)
                        and "percentage points" in caption.lower()
                    ):
                        unit = "pp"
                    elif not re.search(
                        r"\b(?:n|size|count|time|seconds|ms|pairs|samples)\b",
                        header,
                        re.I,
                    ):
                        unit = "percent"
            if (
                unit == "number"
                and idx
                and not re.search(
                    r"数量|样本|时间|成本|\b(?:count|n|latency|ms|seconds|size|bytes|cost)\b",
                    header,
                    re.I,
                )
                and (
                    (
                        not re.search(PANEL_METRIC, caption, re.I)
                        and re.search(r"(?:×|\\times|\*)\s*100\b(?!\.\d)", caption)
                    )
                    or re.search(r"(?:×|\\times|\*)\s*100\s*[$)}]*$", header)
                )
            ):
                unit = "scaled100"
            if (
                unit == "number"
                and idx
                and re.search(r"(?:分数|得分|score).*?乘\s*100(?!\d)", caption, re.I)
                and re.search(r"分$|^分差|score", header, re.I)
            ):
                unit = "scaled100"
            if (
                table in percent_tables
                and idx
                and unit == "number"
                and not re.search(
                    r"数量|样本|次数|成本|时间|\b(?:count|n|latency|ms|size)\b",
                    header,
                    re.I,
                )
            ):
                unit = "percent"
                loc["unit_basis"] = "preceding_table_note"
            section_metric = panel_scale(caption, header)
            if idx and section_metric and unit == "number":
                unit = "scaled100"
                loc.update(unit_basis="named_metric_scale", panel_metric=section_metric)
            loc.update(
                axis_text=" ".join(
                    v
                    for h, v in zip(heads[:idx], parts[:idx])
                    if re.search(r"输出|编码|mapping|encoding|output", h, re.I)
                )[:128],
                cell_text=parts[idx][:120],
                table=table,
                row=parts[0],
                row_header=heads[0],
                conditions=[
                    v
                    for h, v in zip(heads, parts)
                    if re.search(r"策略|方法|模型|配置|policy|method|model|config", h, re.I)
                ],
                header=header,
                cell=idx + 1,
                caption=caption[:140],
            )
            context = " ".join([parts[0], header, line])
        else:
            start, context = next(
                (
                    (start, part)
                    for start, part in sentences(line)
                    if start <= col - 1 < start + len(part)
                ),
                (0, line),
            )
            if (
                unit == "number"
                and raw.startswith(("+", "−", "-"))
                and re.search(r"个百分点[，,][^，,。；\d]{0,16}$", line[start : col - 1])
                and re.match(r"\s*(?:[。.;；]|$)", line[col - 1 + len(raw) :])
            ):
                unit = "pp"
                loc["unit_basis"] = "parallel_signed_change"
            subject, mode = binding(context, col - 1 - start, previous.get((i, start), ""))
            if mode:
                loc.update(subject=subject, binding=mode)
            # Exact assertion grammar only. Do not infer a subject across
            # qualifiers, negations, planned values or model comparisons.
            metric = r"(accuracy|precision|recall|F1|latency|loss|error|score)"
            plain = re.fullmatch(
                r"([A-Za-z][\w.-]*)\s+(?:achieved|obtained|recorded|had)\s+"
                + re.escape(raw)
                + r"\s+"
                + metric,
                context.strip(),
                re.I,
            )
            chinese = re.fullmatch(
                r"([A-Za-z][A-Za-z0-9_-]*)(?:的)?(准确率|精确率|召回率|延迟)(?:为|是|达到)"
                + re.escape(raw),
                context.strip(),
            )
            if plain or chinese:
                m = plain or chinese
                loc.update(subject=m[1], metric_name=m[2], binding="statement")
        if i not in meta:
            loc["statement"] = context[:300]
        yield loc, value, unit, context


def support(ptr):
    parts = ptr.split("/")
    if len(parts) > 2 and parts[-2] == "tp_fp_fn" and parts[-1] in ("0", "1", "2"):
        return {"0": "tp", "1": "fp", "2": "fn"}[parts[-1]]
    return ""


def scaled(x, unit, names, declared=""):
    declared = declared.lower()
    if unit == "percent" and declared in ("fraction", "proportion", "ratio"):
        yield x * 100, 100
        return
    if unit == "percent" and declared in ("pct", "percent", "percentage", "%"):
        yield x, 1
        return
    if unit == "scaled100":
        yield x * 100, 100
    elif unit == "number":
        yield x, 1
    else:
        if not ("fraction" in names and x and abs(x) <= 1):
            yield x, 1
        if x and abs(x) <= 1 and not names.intersection({"pct", "percent", "pp"}):
            yield x * 100, 100


def qualified_column(header, leaf):
    """Weak tie breaker only for corroborated table rows, never a declaration."""
    selected = re.fullmatch(r"(?:选定|所选|selected)\s+([a-z][a-z0-9_]*)", header.strip(), re.I)
    if selected:
        return schema_key(leaf) == schema_key(selected[1])
    bound = re.fullmatch(
        r"(最小|最大|minimum|maximum)\s*(重叠|距离|误差|成本|overlap|distance|error|cost)"
        r"(?:\s+[A-Z])?",
        header.strip(),
        re.I,
    )
    if not bound:
        return False
    prefix = "minimum" if bound[1].casefold() in ("最小", "minimum") else "maximum"
    noun = {"重叠": "overlap", "距离": "distance", "误差": "error", "成本": "cost"}.get(
        bound[2], bound[2].casefold()
    )
    return schema_key(leaf) in {prefix + noun, prefix[:3] + noun}


def match(text, path, rows, sources, inherited=None, owner=None):
    # A checksum ties a source to an index. Give it precedence only for that paper.
    selected = selected_sources(text, path)
    preferred = set()
    stem = re.sub(r"[-_](?:en|zh|ko)$", "", Path(path).stem.lower())
    for origin, meta in sources.items():
        if not origin.startswith("p1:"):
            continue
        if any(
            not ref["direct"] and (owner or path) in ref["papers"]
            for ref in meta.get("ledgers", [])
        ):
            preferred.add(origin)
        for ref in meta.get("references", []):
            base = re.sub(
                r"[-_](?:fact[-_]sheet|evidence[-_]index|manifest|sources)$",
                "",
                Path(ref["index"]).stem.lower(),
            )
            if base == stem:
                preferred.add(origin)
    lines = text.splitlines()
    tokens = list(occurrences(text, path, inherited))
    schema = TableSchema(tokens, rows, sources)
    requests = defaultdict(set)
    for loc, val, unit, context in tokens:
        requests[unit, min(0, val.as_tuple().exponent)].add(val)
    # Index only requested values. Do not silently choose among large ties.
    buckets = defaultdict(list)
    overflow = defaultdict(list)
    totals = Counter()
    peers = defaultdict(set)
    row_keys = {}
    denominators = defaultdict(set)
    use_units = any(unit != "number" for unit, _ in requests)
    for origin, ptr, labels, x in rows:
        parent = ptr.rpartition("/")[0]
        peers[origin, parent].add(x)
        column = ptr.rpartition("/")[2].lower()
        if column in ("k", "depth", "budget", "step", "seed", "rank", "size", "epoch"):
            row_keys[origin, parent, column] = x
        if ptr.rpartition("/")[2].lower() in (
            "n",
            "denominator",
            "sample_size",
            "n_total",
        ):
            denominators[origin, parent].add(str(x))
        names = words(ptr) if use_units and abs(x) <= 1 else set()
        declared = (
            sources[origin].get("schema", {}).get("units", {}).get(ptr.rpartition("/")[2], "")
        )
        for unit, places in requests:
            for display, scale in scaled(x, unit, names, declared):
                if unit == "number" and places == 0 and x != x.to_integral_value():
                    continue
                rounded = display.quantize(Decimal(1).scaleb(places), rounding=ROUND_HALF_UP)
                if rounded not in requests[unit, places]:
                    continue
                key = (unit, places, rounded)
                totals[key] += 1
                if totals[key] <= 512:
                    tags = words(" ".join(labels) + " " + support(ptr))
                    buckets[key].append((origin, ptr, x, scale, tags))
                else:
                    overflow[key].append((origin, ptr, x, scale, labels))
    table_values = defaultdict(set)
    for loc, val, unit, _ in tokens:
        if "table" in loc and val.as_tuple().exponent < 0:
            table_values[loc["line"]].add((unit, min(0, val.as_tuple().exponent), val))
    # Restrict corroboration to sibling fields in the same source record. A
    # repeated printed value cannot corroborate itself.
    corroboration = defaultdict(set)
    for i, keys in table_values.items():
        for k in keys:
            if totals[k] <= 512:
                for origin, ptr, _, _, _ in buckets[k]:
                    corroboration[i, origin, ptr.rpartition("/")[0]].add(k[2])
    for loc, val, unit, context in tokens:
        key = unit, min(0, val.as_tuple().exponent), val
        terms = words(context)
        header = words(loc.get("header", ""))
        budgets = set(re.findall(r"(?:\b[kK]\s*=?\s*|@)(\d+)\b", loc.get("header", "")))
        splits = {"dev", "test", "train"}
        focus = (header & splits) or (terms & splits)
        related = {
            Decimal(n.replace(",", ""))
            for n in re.findall(r"(?<![\w.])(?:\d{1,3}(?:,\d{3})+|\d{2,})(?![\w.])", context)
        }
        fraction_den, role = rate_role(loc.get("cell_text", context), unit, loc["raw"])
        equal_role = None
        if unit == "number" and loc["raw"].replace(",", "").isdigit():
            for pair in re.finditer(
                r"(?<![\d.,/])(\d+(?:,\d{3})*)\s*[/／]\s*(\d+(?:,\d{3})*)(?![\d/]|[.]\d)",
                lines[loc["line"] - 1],
            ):
                if pair[1] == pair[2] and loc["column"] - 1 in (pair.start(1), pair.start(2)):
                    equal_role = (
                        "numerator" if loc["column"] - 1 == pair.start(1) else "denominator"
                    )
                    loc["fraction_role"] = equal_role
                    break
        hint = (
            subject_hint(lines[loc["line"] - 1], loc["raw"], loc["column"] - 1)
            if "table" not in loc
            else ""
        )
        line_refs = set(re.findall(r"\]\(([^)\n]+)\)", lines[loc["line"] - 1]))
        linked_names = {os.path.normpath(Path(path).parent / r) for r in line_refs}
        choices = buckets[key]
        definitions = schema.lookup(loc)
        if len(definitions) == 1:
            loc["definition"] = definitions[0]
        if len(definitions) > 1:
            loc["method_group"] = definitions
        explicit = {(d["source"], d["pointer"]) for d in definitions}
        if explicit:
            choices = [
                (
                    o,
                    p,
                    x,
                    sc,
                    lab if isinstance(lab, set) else words(" ".join(lab) + " " + support(p)),
                )
                for o, p, x, sc, lab in chain(choices, overflow[key])
                if (o, p) in explicit
            ]
        narrowed = False
        if totals[key] > 512 and not explicit:
            # Do not rank a truncated prefix. Require two distinct companion
            # values from the same row before considering high-frequency counts.
            choices = []
            if "table" in loc and not fraction_den and len(related - {val}) >= 2:
                for origin, ptr, x, scale, labels in chain(buckets[key], overflow[key]):
                    parent = ptr.rpartition("/")[0]
                    if len((peers[origin, parent] & related) - {val, x}) >= 2:
                        tags = (
                            labels
                            if isinstance(labels, set)
                            else words(" ".join(labels) + " " + support(ptr))
                        )
                        choices.append((origin, ptr, x, scale, tags))
                        if len(choices) > 512:
                            break
            if not choices and fraction_den and "table" in loc:
                for origin, ptr, x, scale, labels in chain(buckets[key], overflow[key]):
                    if fraction_den not in denominators.get((origin, ptr.rpartition("/")[0]), ()):
                        continue
                    tags = (
                        labels
                        if isinstance(labels, set)
                        else words(" ".join(labels) + " " + support(ptr))
                    )
                    choices.append((origin, ptr, x, scale, tags))
                    if len(choices) > 512:
                        break
            if not choices and hint and fraction_den:
                for origin, ptr, x, scale, labels in chain(buckets[key], overflow[key]):
                    if Decimal(fraction_den) not in peers[origin, ptr.rpartition("/")[0]]:
                        continue
                    tags = (
                        labels
                        if isinstance(labels, set)
                        else words(" ".join(labels) + " " + support(ptr))
                    )
                    if hint in tags:
                        choices.append((origin, ptr, x, scale, tags))
                    if len(choices) > 512:
                        break
            if not choices or len(choices) > 512:
                yield dict(loc, unit=unit, status="crowded", matches=totals[key], links=[])
                continue
            narrowed = True
        ranked = []
        focus_text = loc.get("header", context)
        scope = facets(focus_text)
        denom = fraction_den or explicit_denominator(focus_text)
        label = metric_tags(focus_text)
        field_names = column_names(focus_text) if "table" in loc else set()
        subject = loc.get("subject")
        discarded = Counter()
        requested = re.search(
            r"\b(?:run|version|revision)(?:\s*[:=]\s*|\s+)([a-zA-Z0-9_-]*\d[a-zA-Z0-9_-]*(?:\.\d+)*)\b",
            context,
            re.I,
        )
        row_field = loc.get("row_header", "").strip("$ ").lower()
        row_value = loc.get("row", "").strip("$ ").replace(",", "")
        condition_terms = set()
        for value in loc.get("conditions", []):
            for phrase, token in (
                ("普通", "ordinary"),
                ("固定", "fixed"),
                ("随机", "random"),
                ("剩余", "remaining"),
            ):
                if phrase in value:
                    condition_terms.add(token)
        phases = (
            partitions(loc.get("header", "") + " " + loc.get("row", ""))
            if "table" in loc
            else local_partition(lines[loc["line"] - 1], loc["column"])
        )
        pair_labels = (
            paired_label(lines[loc["line"] - 1], loc["column"]) if "table" not in loc else None
        )
        resource = numeric_role(lines[loc["line"] - 1], loc["column"], loc["raw"])
        by_source = {}
        for origin, ptr, x, scale, tags in choices:
            identity = sources[origin]["identity"]
            if origin not in by_source:
                by_source[origin] = mentions_version(context, identity)
            if requested:
                expected = requested[1].lower()
                keyset = (
                    ("run_id", "run_path")
                    if requested[0].lower().startswith("run")
                    else ("version", "experiment_version", "revision", "path_version")
                )
                available = {identity[k].lower() for k in keyset if k in identity}
                if expected not in available and "v" + expected not in available:
                    discarded["version"] += 1
                    continue
            split = tags & {"dev", "test", "train"}
            field_tokens = set(re.findall("[a-z]+", ptr.lower()))
            if (
                pair_labels
                and pair_labels[1] in field_tokens
                and pair_labels[0] not in field_tokens
            ):
                discarded["paired_label"] += 1
                continue
            resource_match = False
            if resource:
                known_units = field_tokens & {"seconds", "ms", "milliseconds", "bytes"}
                if "milliseconds" in known_units:
                    known_units.remove("milliseconds")
                    known_units.add("ms")
                if known_units and resource not in known_units:
                    discarded["resource_unit"] += 1
                    continue
                resource_match = known_units == {resource}
            phase_match = False
            declared_axes = sources[origin].get("axes", {}).get(ptr.rpartition("/")[0], {})
            source_unit = sources[origin].get("schema", {}).get("units", {}).get(
                ptr.rsplit("/", 1)[1]
            ) or declared_axes.get("unit", "")
            if resource and source_unit.casefold() in {
                "milliseconds",
                "seconds",
                "ms",
                "bytes",
            }:
                ext_unit = source_unit.casefold().replace("milliseconds", "ms")
                if ext_unit != resource:
                    discarded["resource_unit"] += 1
                    continue
                resource_match = True
            if len(phases) == 1:
                available_phases = set(profile(ptr, sources[origin])["partitions"])
                if available_phases and phases.isdisjoint(available_phases):
                    discarded["partition"] += 1
                    continue
                phase_match = phases == available_phases
            elif len(focus) == 1 and split and not focus & split:
                continue
            parent, _, leaf = ptr.rpartition("/")
            if (
                leaf.lower() in {"threshold", "cutoff"}
                and not re.search(r"threshold|cutoff|阈值", focus_text, re.I)
                and (
                    unit == "percent"
                    or label & {"accuracy", "recall", "precision", "rate", "score"}
                )
            ):
                discarded["threshold_as_metric"] += 1
                continue
            row_key = row_keys.get((origin, parent, row_field))
            row_exact = row_key is not None and str(row_key) == row_value
            if row_key is not None and row_value.isdigit() and not row_exact:
                discarded["row_key"] += 1
                continue
            source_scope = facets(
                ptr + " " + " ".join(declared_axes.get(k, "") for k in ("metric", "aggregation"))
            )
            if declared_axes.get("denominator") and denom and declared_axes["denominator"] != denom:
                discarded["denominator"] += 1
                continue
            if any(k in source_scope and source_scope[k] != v for k, v in scope.items()):
                discarded["scope"] += 1
                continue
            known = denominators.get((origin, parent))
            if unit == "pp" and re.search(
                r"(?:^|_)(?:n|count|counts|total|size|steps|epochs|seed|id|denominator|numerator|trials|samples|seconds|bytes)$",
                leaf,
                re.I,
            ):
                discarded["count_as_change"] += 1
                continue
            if unit == "percent" and leaf.lower() in {
                "successes",
                "count",
                "denominator",
                "n",
                "total",
                "seed",
                "id",
            }:
                discarded["count_as_rate"] += 1
                continue
            if denom and known and denom not in known:
                discarded["denominator"] += 1
                continue
            anchors = tags & terms
            companions = (peers[origin, ptr.rpartition("/")[0]] & related) - {x, val}
            if "table" in loc:
                companions |= corroboration[loc["line"], origin, ptr.rpartition("/")[0]] - {val}
            # A K-specific count can be nested one level below the record
            # containing the other columns. Require an explicit matching K.
            group = re.fullmatch(r"(.+)/(?:budgets?|top_k|at_k)/(\d+)/[^/]+", ptr, re.I)
            if group and len(budgets) == 1:
                if group[2] not in budgets:
                    continue
                anchors.add("K=" + group[2])
                siblings = corroboration[loc["line"], origin, group[1]] - {val}
                if len(siblings) >= 2:
                    companions |= siblings
            if (
                subject
                and not explicit
                and not (words(subject) & tags or subject.casefold() in ptr.lower().split("/"))
            ):
                discarded["subject"] += 1
                continue
            aligned = set(scope.values()) & set(source_scope.values())
            direct = metric_tags(leaf.split(":")[0]) & label
            # A plain table count has little context. Prefer the corresponding
            # column only with explicit header support.
            metric = bool(direct) if "table" in loc else False
            ids = by_source[origin]
            summary = bool(
                re.search(r"/(?:points|estimates|aggregates|summary|overall)/", ptr, re.I)
                and aligned
                and not re.search(r"threshold|cutoff|阈值", focus_text, re.I)
            )
            row_support = len(companions) >= 2 and "table" in loc
            linked = origin.startswith("p1:") and origin[3:] in linked_names
            # Preserve old and corrected versions, even when identical in value.
            active = origin in selected
            adjacent = bool(hint and (hint in tags or hint == leaf.lower()))
            aggregate = bool(
                "table" in loc
                and re.search(r"(?:平均|mean|average)", loc.get("caption", ""), re.I)
                and not re.search(r"(?:^|[/_])seeds?(?:[_/]|$)", ptr, re.I)
            )
            primary = primary_mapping(ptr, sources[origin])
            # Intervals and point estimates may coincide after rounding.
            point = (
                "table" in loc
                and bool(re.match(r"^[^()]*[（(]", loc["cell_text"]))
                and (loc["cell_text"].split("(")[0].split("（")[0].strip("*$ ") == loc["raw"])
            )
            interval = bool(
                re.search(r"(?:^|[/_])(?:ci|interval|lower|upper|lo|hi)(?:[/_]|$)", ptr, re.I)
            )
            primary_paths = [
                n
                for n, v in sources[origin].get("schema", {}).items()
                if n.startswith("primary_") and any(a in ptr.split("/")[:-1] for a in v)
            ]
            # When the heading describes a whole panel, a summary is stronger
            # than an auxiliary control or audit unless that comparison is named.
            main_summary = bool(
                "table" in loc
                and re.search(r"\b(?:total|pooled|overall|all)\b|合计|总体", focus_text, re.I)
                and re.search(r"(?:^|[/-])summary\.", origin, re.I)
                and not re.search("control|ablation|audit|对照|消融", context, re.I)
            )
            # Explicit subgroup result, not a count in a sibling experiment.
            named_scope = bool(
                re.search(r"\b(?:select(?:ed|or)?|subset)\b", context, re.I)
                and re.search(r"selected|subset", ptr, re.I)
            )
            score = (
                bool(explicit),
                bool(ids),
                phase_match,
                resource_match,
                linked,
                active,
                origin in preferred,
                point and not interval,
                bool(denom and known),
                len(aligned),
                *context_score(loc, ptr, sources[origin], path),
                "table" not in loc and len(companions) >= 2,
                adjacent,
                role_match(role, leaf.lower()),
                row_exact,
                row_support,
                named_scope,
                schema_key(leaf) in field_names,
                row_support and qualified_column(focus_text, leaf),
                len(condition_terms & tags),
                main_summary,
                summary,
                metric,
                aggregate,
                len(anchors & header),
                len(anchors),
                primary,
                len(companions),
            )
            ranked.append(
                (
                    score,
                    dict(
                        source=origin,
                        pointer=ptr,
                        source_value=str(x),
                        scale=scale,
                        paper_index=origin in preferred,
                        explicit_selection=active,
                        adjacent=hint if adjacent else None,
                        linked_in_line=linked,
                        main_summary=main_summary,
                        primary_mapping=primary,
                        primary_paths=primary_paths,
                        rate_role=role,
                        row_key_match=row_exact,
                        statistical_scope=sorted(
                            aligned
                            | (phases if phase_match else set())
                            | ({resource} if resource_match else set())
                        ),
                        version_matches=ids,
                        denominator=sorted(known or ()),
                        field_terms=sorted(direct),
                        anchors=sorted(anchors),
                        same_record=sorted(map(str, companions))[:6],
                    ),
                )
            )
        raw_count = len(ranked)
        ranked = group_links(ranked, sources)
        trace_alternatives(ranked, sources)
        top = max((s for s, _ in ranked), default=(0, 0, 0))
        winners = [r for s, r in ranked if s == top]
        if equal_role:
            pair = separate_fraction(ranked, equal_role) if val and totals[key] <= 512 else []
            winners = [r for _, r in pair]
            if winners:
                loc["resolution"] = "paired_fraction_roles"
                winners[0]["rate_role"] = equal_role
            else:
                loc["fraction_pending"] = True
        if len(winners) == 1 and len(ranked) > 1:
            winner = winners[0]
            alternatives = [
                dict(source=r["source"], pointer=r["pointer"])
                for _, r in ranked
                if r is not winner
                and (
                    r["source"] != winner["source"]
                    or (
                        winner["statistical_scope"]
                        and winner["statistical_scope"] == r["statistical_scope"]
                    )
                )
            ]
            if alternatives:
                winner["competing_count"] = len(alternatives)
                winner["competing_examples"] = alternatives[:4]
        if len(definitions) > 1:
            winners = [r for _, r in ranked] if len(ranked) == len(definitions) else []
        if any(sources[r["source"]].get("schema", {}).get("conflicts") for r in winners):
            loc["conflicting_declarations"] = True
            winners = []
        if len(ranked) > 1 and loc.get("binding") == "unordered":
            # Co-occurring numbers cannot establish entity order.
            winners = [r for _, r in ranked]
        if (
            "table" in loc
            and 1 < len(winners) <= 10
            and not explicit
            and not equal_role
            and not discarded
            and loc.get("binding") != "unordered"
        ):
            resolution = resolve_panel(loc, winners, sources[winners[0]["source"]])
            if resolution:
                winner, reason = resolution
                loc.update(resolution=reason, alternatives=winners)
                winners = [winner]
        status = (
            "unresolved"
            if not winners
            else ("ambiguous" if len(winners) > 1 else "candidate" if any(top) else "weak")
        )
        for ref in winners[:12]:
            ref["experiment"] = profile(ref["pointer"], sources[ref["source"]])
        if winners and equal_role and len(winners) == 1:
            status = "candidate"
        if status == "weak" and abs(val) in (0, 1):
            # An unqualified 0/1 is common in flags, bounds and protocol settings.
            loc["unqualified_binary"] = winners
            winners = []
            status = "unresolved"
        yield dict(
            loc,
            unit=unit,
            status=status,
            threshold_families=threshold_families(ranked, sources),
            matches=totals[key],
            row_filtered=narrowed,
            groups=len(ranked),
            duplicates=raw_count - len(ranked),
            excluded=dict(discarded),
            tied=len(winners),
            links=winners[:10],
        )


def project_roots(root, extra, workspace):
    projects = [root, *extra]
    if workspace:
        parent = workspace.resolve(strict=True)
        if parent.parent == parent or parent == Path.home() or not parent.is_dir():
            raise ValueError("specify a dedicated collection of research projects")
        for d in sorted(parent.iterdir()):
            if d.name.startswith(".") or d.is_symlink() or not d.is_dir() or d == root:
                continue
            if any(
                (d / key).is_dir() and not (d / key).is_symlink()
                for key in (
                    "research-atlas",
                    "research",
                    "experiments",
                    "results",
                    "runs",
                    "artifacts",
                    "outputs",
                )
            ):
                projects.append(d)
    if len(projects) > 6:
        raise ValueError("select up to six projects per scan with --also-root")
    return projects


def table_fragments(root, papers):
    """Recognize simple static TeX table includes. Never expand macros or run TeX."""
    found = {}
    for name in papers:
        if not name.endswith(".tex"):
            continue
        lines = read(local(root, name)).decode("utf-8-sig").splitlines()
        header = None
        for i, line in enumerate(lines):
            if r"\begin{tabular" in line or r"\end{tabular" in line:
                header = None
            if "&" in line and line.strip().endswith(r"\\"):
                header = cells(line, "&")
            m = re.fullmatch(r"\s*\\(?:input|readrows)(?:\s+|\{)([\w.-]+\.tex)\}?\s*", line)
            if not (m and header):
                continue
            child = (Path(name).parent / m[1]).as_posix()
            if child == name or not local(root, child).is_file():
                continue
            caption = next((s for s in lines[i + 1 : i + 9] if r"\caption{" in s), "")
            found[child] = (
                (name, (header, caption, f"{name}:L{i + 1}")) if child not in found else None
            )
    return {k: v for k, v in found.items() if v}


def scan(root, papers=None, extra=(), allow_synthetic=False, workspace=None, cache_dir=None):
    root = root.resolve(strict=True)
    sources, records, issues, roots = {}, [], [], []
    projects = project_roots(root, extra, workspace)
    cache = FieldIndex(cache_dir, projects) if cache_dir else None
    papers = list(papers or [])
    for candidate in projects:
        folder = candidate.resolve(strict=True)
        if not folder.is_dir() or folder.parent == folder or folder == Path.home():
            raise ValueError("select a specific research project")
        if any(folder.is_relative_to(r) or r.is_relative_to(folder) for r in roots):
            raise ValueError("roots must be disjoint")
        roots.append(folder)
        discovered, meta, data, warnings = discover(
            folder,
            allow_synthetic,
            papers=papers if folder == root else (),
            cache=cache,
        )
        if folder == root and not papers:
            if len(discovered) != 1:
                for source in meta.values():
                    source.pop("axes", None)
                    source.pop("panels", None)
                    source.pop("dimensions", None)
                    source.pop("calculations", None)
                return dict(
                    status="select_manuscript",
                    papers=discovered,
                    issues=warnings,
                    roots=[str(root)],
                    sources={"p1:" + k: v for k, v in meta.items()},
                )
            papers = discovered
        prefix = f"p{len(roots)}:"
        if len(records) + len(data) > 600000:
            raise ValueError("too many fields across projects, narrow the selected roots")
        recover(folder, data, meta, warnings)
        sources.update({prefix + k: v for k, v in meta.items()})
        records.extend((prefix + k, *rest) for k, *rest in data)
        issues.extend(prefix + w for w in warnings)
    cfg, _ = layout(root)
    ledger = local(root, cfg.get("claims_file", "research/claims.tsv"))
    result = dict(
        status="review_required",
        roots=list(map(str, roots)),
        sources=sources,
        fields=len(records),
        issues=issues,
        manuscripts={},
    )
    if cache:
        result["cache"] = cache.stats
    for origin, meta in sources.items():
        meta["identity"] = versions(origin, meta)
    connect(sources)
    result["arithmetic"] = recompute(records, sources)
    for src, checks in result["arithmetic"].items():
        sources[src]["endpoint_checks"] = checks
    includes = table_fragments(root, papers)
    for name in dict.fromkeys([*papers, *includes]):
        if Path(name).suffix.lower() not in {".tex", ".md", ".txt"}:
            raise ValueError("expected Markdown, TeX or plain text")
        raw = read(local(root, name))
        text = raw.decode("utf-8-sig")
        with localcontext() as ctx:
            ctx.prec = 128
            owner, inherited = includes.get(name, (None, None))
            links = narrow(list(match(text, name, records, sources, inherited, owner)))
        doc = dict(
            sha256=digest(raw),
            links=links,
            summary=dict(Counter(t["status"] for t in links)),
        )
        if owner:
            doc["included_by"] = owner
        if ledger.is_file():
            try:
                data = read(ledger)
                doc["claims_sha256"] = digest(data)
                doc["claims"] = locate_claims(data.decode("utf-8-sig"), text, links)
            except (ValueError, OSError, csv.Error) as exc:
                issues.append(f"claim ledger: {exc}")
        result["manuscripts"][name] = doc
    for source in sources.values():
        source.pop("axes", None)
        source.pop("endpoint_checks", None)
        source.pop("panels", None)
        source.pop("dimensions", None)
        source.pop("calculations", None)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path.cwd())
    p.add_argument("--also-root", type=Path, action="append", default=[])
    p.add_argument("--paper", action="append")
    p.add_argument(
        "--workspace",
        type=Path,
        help="Authorized parent of sibling project directories",
    )
    p.add_argument("--include-synthetic", action="store_true")
    p.add_argument("--cache-dir", type=Path, help="Private field cache outside the projects")
    args = p.parse_args()
    try:
        report = scan(
            args.root,
            args.paper,
            args.also_root,
            args.include_synthetic,
            args.workspace,
            args.cache_dir,
        )
    except (OSError, ValueError, ArithmeticError, TypeError, RecursionError) as exc:
        print(f"Cannot index evidence: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    return 0 if report["status"] == "review_required" else 1


if __name__ == "__main__":
    sys.exit(main())
