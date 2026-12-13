#!/usr/bin/env python3
"""Discover local result candidates for quantitative statements and table cells."""
from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP, localcontext
import json
from pathlib import Path
import re
import sys

from claim_links import extract_text, locate_claims, parse_token
from evidence_sources import digest, discover, layout, local, read
from relations import sentences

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
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    text = re.sub(r"held[- ]out", "heldout", text.lower())
    return {
        SYNONYMS.get(s, s)
        for s in re.findall(r"[a-z][a-z0-9]+|[\u4e00-\u9fff]+", text)
        if s not in STOP
    }


def cells(line, sep):
    line = line.strip().strip("|") if sep == "|" else line
    return [x.strip().rstrip("\\").strip() for x in re.split(r"(?<!\\)" + re.escape(sep), line)]


def occurrences(text, path):
    """Index cells without treating header digits as measurements."""
    headers, caption, title, table_id = [], "", "", ""
    meta = {}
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
            loc.update(
                table=table,
                row=parts[0],
                header=header,
                cell=idx + 1,
                caption=caption[:140],
            )
            context = " ".join([parts[0], header, line])
        else:
            context = next(
                (part for start, part in sentences(line) if start <= col - 1 < start + len(part)),
                line,
            )
        if i not in meta:
            loc["statement"] = context[:300]
        yield loc, value, unit, context


def support(ptr):
    parts = ptr.split("/")
    if len(parts) > 2 and parts[-2] == "tp_fp_fn" and parts[-1] in ("0", "1", "2"):
        return {"0": "tp", "1": "fp", "2": "fn"}[parts[-1]]
    return ""


def scaled(x, unit, names):
    if unit == "number":
        yield x, 1
    else:
        if not ("fraction" in names and x and abs(x) <= 1):
            yield x, 1
        if x and abs(x) <= 1 and not names.intersection({"pct", "percent", "pp"}):
            yield x * 100, 100


def match(text, path, rows, sources):
    # A checksum ties a source to an index. Give it precedence only for that paper.
    preferred = set()
    stem = re.sub(r"[-_](?:en|zh|ko)$", "", Path(path).stem.lower())
    for origin, meta in sources.items():
        if not origin.startswith("p1:"):
            continue
        for ref in meta.get("references", []):
            base = re.sub(
                r"[-_](?:fact[-_]sheet|evidence[-_]index|manifest|sources)$",
                "",
                Path(ref["index"]).stem.lower(),
            )
            if base == stem:
                preferred.add(origin)
    tokens = list(occurrences(text, path))
    requests = defaultdict(set)
    for loc, val, unit, context in tokens:
        requests[unit, min(0, val.as_tuple().exponent)].add(val)
    # Index only requested values. Do not silently choose among large ties.
    buckets = defaultdict(list)
    totals = Counter()
    peers = defaultdict(set)
    for origin, ptr, labels, x in rows:
        parent = ptr.rpartition("/")[0]
        peers[origin, parent].add(x)
        names = words(ptr)
        for unit, places in requests:
            for display, scale in scaled(x, unit, names):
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
        if totals[key] > 512:
            yield dict(loc, unit=unit, status="crowded", matches=totals[key], links=[])
            continue
        terms = words(context)
        header = words(loc.get("header", ""))
        budgets = set(re.findall(r"(?:\b[kK]\s*=?\s*|@)(\d+)\b", loc.get("header", "")))
        splits = {"dev", "test", "train"}
        focus = (header & splits) or (terms & splits)
        related = {
            Decimal(n.replace(",", ""))
            for n in re.findall(r"(?<![\w.])(?:\d{1,3}(?:,\d{3})+|\d{2,})(?![\w.])", context)
        }
        ranked = []
        for origin, ptr, x, scale, tags in buckets[key]:
            split = tags & {"dev", "test", "train"}
            if len(focus) == 1 and split and not focus & split:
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
            score = (
                origin in preferred,
                len(anchors & header),
                len(anchors),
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
                        anchors=sorted(anchors),
                        same_record=sorted(map(str, companions))[:6],
                    ),
                )
            )
        top = max((s for s, _ in ranked), default=(0, 0, 0))
        winners = [r for s, r in ranked if s == top]
        if len(ranked) > 1 and re.search(r"分别|依次|\brespectively\b", context, re.I):
            # Co-occurring numbers cannot establish entity order.
            winners = [r for _, r in ranked]
        status = (
            "unresolved"
            if not winners
            else ("ambiguous" if len(winners) > 1 else "candidate" if any(top) else "weak")
        )
        yield dict(
            loc,
            unit=unit,
            status=status,
            matches=totals[key],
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


def scan(root, papers=None, extra=(), allow_synthetic=False, workspace=None):
    root = root.resolve(strict=True)
    sources, records, issues, roots = {}, [], [], []
    for candidate in project_roots(root, extra, workspace):
        folder = candidate.resolve(strict=True)
        if not folder.is_dir() or folder.parent == folder or folder == Path.home():
            raise ValueError("select a specific research project")
        if any(folder.is_relative_to(r) or r.is_relative_to(folder) for r in roots):
            raise ValueError("roots must be disjoint")
        roots.append(folder)
        discovered, meta, data, warnings = discover(folder, allow_synthetic)
        if folder == root and not papers:
            if len(discovered) != 1:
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
    for name in papers:
        if Path(name).suffix.lower() not in {".tex", ".md", ".txt"}:
            raise ValueError("expected Markdown, TeX or plain text")
        raw = read(local(root, name))
        text = raw.decode("utf-8-sig")
        with localcontext() as ctx:
            ctx.prec = 128
            links = list(match(text, name, records, sources))
        doc = dict(
            sha256=digest(raw),
            links=links,
            summary=dict(Counter(t["status"] for t in links)),
        )
        if ledger.is_file():
            try:
                data = read(ledger)
                doc["claims_sha256"] = digest(data)
                doc["claims"] = locate_claims(data.decode("utf-8-sig"), text, links)
            except (ValueError, OSError, csv.Error) as exc:
                issues.append(f"claim ledger: {exc}")
        result["manuscripts"][name] = doc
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
    args = p.parse_args()
    try:
        report = scan(
            args.root,
            args.paper,
            args.also_root,
            args.include_synthetic,
            args.workspace,
        )
    except (OSError, ValueError, ArithmeticError, TypeError, RecursionError) as exc:
        print(f"Cannot index evidence: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    return 0 if report["status"] == "review_required" else 1


if __name__ == "__main__":
    sys.exit(main())
