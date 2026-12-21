#!/usr/bin/env python3
"""Read-only claim indexing for explicit local results. No semantic verdicts."""
from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
import hashlib
import io
import json
from pathlib import Path
import re
import sys

from extract_audit_items import NUMBER_RE, extract_text
from relations import PRONOUN, compare, following_owner, mentions, sentences, spans


def unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError(f"duplicate key {k}")
        result[k] = v
    return result


def read(root, name):
    if not isinstance(name, str) or Path(name).is_absolute():
        raise ValueError("expected a relative file name")
    path = (root / name).resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"outside project or not a file: {name}")
    raw = path.read_bytes()
    return raw.decode("utf-8-sig"), hashlib.sha256(raw).hexdigest()


LABEL = re.compile(r"[A-Za-z\u4e00-\u9fff][\w+ .-]{1,47}")


def leaves(obj, pointer="", names=()):
    if isinstance(obj, list):
        for i, row in enumerate(obj):
            yield from leaves(row, f"{pointer}/{i}", names)
    elif isinstance(obj, dict):
        # Recover short row identifiers without treating arbitrary prose as aliases.
        row_names = tuple(v for v in obj.values() if isinstance(v, str)
                          and LABEL.fullmatch(v) and len(v.split()) <= 4)
        for k, v in obj.items():
            key = k.replace("~", "~0").replace("/", "~1")
            yield from leaves(v, f"{pointer}/{key}", names + row_names + (k,))
    elif isinstance(obj, (str, int, Decimal)) and not isinstance(obj, bool):
        try:
            x = Decimal(obj)
        except InvalidOperation:
            return
        if x.is_finite():
            yield pointer, names, x


def fields(text, path, labels, *, row_filter=None, on_row=None):
    ext = Path(path).suffix.lower()
    if ext == ".json":
        if labels:
            raise ValueError("labels are CSV/TSV columns")
        yield from leaves(json.loads(text, object_pairs_hook=unique, parse_float=Decimal))
    elif ext in (".csv", ".tsv"):
        rows = csv.reader(io.StringIO(text, newline=""), delimiter="," if ext == ".csv" else "\t",
                          strict=True)
        header = next(rows, [])
        if not header or len(set(header)) != len(header) or not set(labels) <= set(header):
            raise ValueError("invalid columns or labels")
        for i, values in enumerate(rows):
            if len(values) != len(header):
                raise ValueError(f"malformed row {i}")
            row = dict(zip(header, values))
            if row_filter is not None and not row_filter(row):
                continue
            if on_row:
                on_row(i, row)
            names = tuple(row.pop(k) for k in labels)
            yield from leaves(row, f"/{i}", names)
    else:
        raise ValueError("expected JSON, CSV or TSV results")


def terms(values):
    if not isinstance(values, list) or any(not isinstance(v, str) or not v.strip() for v in values):
        raise ValueError("expected an array of nonempty strings")
    return values


def index(root, sources):
    records, receipts = [], {}
    for src in sources:
        if not isinstance(src, dict) or set(src) - {
                "path", "run", "split", "sha256", "labels", "include", "unit", "scale", "context"}:
            raise ValueError("unknown source option")
        name = src["path"]
        run = src["run"]
        if not isinstance(run, str) or not run.strip() or run in receipts:
            raise ValueError("give each source a distinct run ID")
        text, digest = read(root, name)
        if "sha256" in src and digest != src["sha256"]:
            raise ValueError(f"version mismatch: {name}")
        unit, scale = src.get("unit", "number"), src.get("scale", 1)
        if unit not in {"number", "percent", "pp"} or type(scale) is not int or scale not in (1, 100):
            raise ValueError("invalid display unit or scale")
        include = terms(src.get("include", []))
        context = terms(src.get("context", []))
        labels = terms(src.get("labels", []))
        if len(set(labels)) != len(labels) or any(not i.startswith("/") for i in include):
            raise ValueError("duplicate label or invalid field pointer")
        n = len(records)
        for ptr, keys, value in fields(text, name, labels):
            if include and not any(pointer_matches(pattern, ptr) for pattern in include):
                continue
            records.append((value * scale, unit, run, ptr, keys, context, str(value)))
        if len(records) == n:
            raise ValueError(f"no selected numeric fields: {run}")
        receipts[run] = dict(path=name, split=src.get("split"), sha256=digest, context=context,
                             pinned="sha256" in src, fields=len(records)-n, scale=scale, unit=unit)
    return records, receipts


def pointer_matches(pattern, ptr):
    a, b = pattern.split("/"), ptr.split("/")
    return len(a) == len(b) and all(x in ("*", y) for x, y in zip(a, b))


def parse_token(token, suffix):
    unit = "number"
    if token.endswith(("%", "％")) or re.match(r"\s*percent\b", suffix, re.I):
        unit = "percent"
    if re.match(r"\s*(?:percentage points?(?![A-Za-z0-9_])|pp(?![A-Za-z0-9_])|个百分点)", suffix, re.I):
        unit = "pp"
    literal = re.sub(r"\\ensuremath\{(.)\}", r"\1", token)
    literal = literal.translate(str.maketrans("−－＋", "--+", ",%％\\ \t"))
    return Decimal(literal), unit


def label(s):
    return re.sub(r"[_-]+", " ", s).strip().casefold()


def link(text, path, records, aliases, entities=None):
    """Search by unit and printed precision, then rank by field and row context."""
    by_precision = {}
    by_unit = defaultdict(list)
    lexicon = {}
    siblings = defaultdict(set)
    # Keep method identifiers separate from split names and metric words.
    subjects = {}
    owners = {}
    split_terms = set()
    explicit = {label(v): k for k, variants in (entities or {}).items() for v in [k, *variants]}
    for value, unit, run, ptr, keys, required, raw in records:
        names = set()
        siblings[run, ptr.rpartition("/")[0]].add(Decimal(raw))
        owners[run, ptr] = set()
        split_terms.update(required)
        for key in keys[:-1]:
            variants = [label(key), *aliases.get(key, ())]
            for variant in variants:
                if entities:
                    canonical = explicit.get(label(variant))
                    if canonical:
                        subjects[canonical] = entities[canonical]
                        owners[run, ptr].add(canonical)
                elif len(variant) >= 3 and any(c.isalpha() for c in variant) and variant not in required:
                    subjects[variant] = [variant]
                    owners[run, ptr].add(variant)
        for key in keys:
            if len(key) >= 3 and any(c.isalpha() for c in key):
                normalized = label(key)
                names.add(normalized)
                # Compound labels may be abbreviated in prose. Only retain meaningful parts.
                if " " in normalized:
                    names.update(w for w in normalized.split() if len(w) >= 5 and w.isalpha()
                                 and w not in {"value", "score", "total", "count", "ratio", "other"})
            names.update(aliases.get(key, ()))
        for word in names.union(required):
            if word:
                lexicon[word] = [word]
        by_unit[unit].append((value, run, ptr, names, required, raw))
    lines = text.splitlines()
    contexts = {}
    for item in extract_text(text, path):
        if item["kind"] not in ("number", "percentage"):
            continue
        line, col, tok = item["line"], item["column"], item["raw_token"]
        s = lines[line-1]
        value, unit = parse_token(tok, s[col-1+len(tok):])
        precision = Decimal(1).scaleb(min(0, value.as_tuple().exponent))
        key = unit, precision.as_tuple().exponent
        if key not in by_precision:
            lookup = defaultdict(list)
            # A large integer seed can share a file with a high-precision metric.
            # Quantizing it to the paper's decimal places can exceed 28 digits.
            with localcontext() as ctx:
                ctx.prec = max(ctx.prec, 128)
                for x, run, ptr, names, required, raw in by_unit[unit]:
                    if unit == "number" and precision == 1 and x != x.to_integral_value():
                        continue  # Do not turn arbitrary fractions into integer counts.
                    try:
                        rounded = x.quantize(precision, rounding=ROUND_HALF_UP)
                    except InvalidOperation as exc:
                        raise ValueError(f"unsupported numeric precision at {run} {ptr}") from exc
                    lookup[rounded].append((run, ptr, names, required, raw))
            by_precision[key] = lookup
        if line not in contexts:
            # An adjacent plain prose line may supply a missing subject. Never join table rows.
            prev = lines[line-2] if line > 1 and "|" not in s and "|" not in lines[line-2] else ""
            previous = next((s for _, s in reversed(list(sentences(prev))) if s.strip()), "")
            contexts[line] = []
            for start, part in sentences(s):
                if part.strip():
                    prior = list(dict.fromkeys(mentions(previous, subjects)))
                    ref = re.match(r"^(?:the (former|latter)\b|(前者|后者))", part.strip(), re.I)
                    who = None
                    if PRONOUN.match(part.strip()) and len(prior) == 1:
                        who = prior[0]
                    elif ref and len(prior) == 2:
                        who = prior[0 if ref.group().lower() in ("the former", "前者") else 1]
                    nearby = {parse_token(m.group(), "")[0] for m in NUMBER_RE.finditer(part)}
                    actors = spans(part, subjects) if entities else []
                    contexts[line].append((start, set(mentions(part, lexicon)),
                                           set(mentions(previous, lexicon)), who, nearby, actors))
                    previous = part
        start, local, previous, who, nearby, actors = next(
            ctx for ctx in reversed(contexts[line]) if ctx[0] < col)
        who = following_owner(s[start:], col-1-start+len(tok), actors) or who
        if who is None and actors:
            preceding = [name for _, b, name in actors if start+b <= col-1]
            if len(set(preceding)) == 1:
                who = preceding[0]
        matches = []
        for run, ptr, names, required, raw in by_precision[key].get(value, []):
            active = local if local & split_terms else local | previous
            if not set(required) <= active:
                continue
            near = names & local
            inherited = (names & previous) - near
            # Co-occurring counts can disambiguate repeated totals in different panels.
            # Small constants and the focal value itself carry very little information.
            peers = siblings[run, ptr.rpartition("/")[0]]
            shared = sorted(str(x) for x in nearby & peers
                            if x != value and x != Decimal(raw) and abs(x) >= 10)
            declared = owners[run, ptr]
            conflict = bool(who and declared and who not in declared)
            score = (int(who in declared), len(near), len(shared))
            matches.append((score, dict(run=run, pointer=ptr, source_value=raw,
                                        anchors=sorted(near), previous=sorted(inherited),
                                        same_record=shared, subject=who, conflict=conflict)))
        best = max((m[0] for m in matches), default=(0, 0, 0))
        top = [m for score, m in matches if score == best]
        status = ("unresolved" if not top else "conflict" if all(m["conflict"] for m in top)
                  else "ambiguous" if len(top) > 1
                  else "candidate" if any(best) else "weak")
        yield dict(line=line, column=col, raw=tok, unit=unit, status=status,
                   alternatives=len(matches), tied=len(top), links=top[:10])


def locate_claims(ledger, manuscript, rows):
    """Join existing active claims without rewriting evidence status or guessing paraphrases."""
    table = csv.DictReader(io.StringIO(ledger, newline=""), delimiter="\t", strict=True)
    header = table.fieldnames or []
    if len(set(header)) != len(header) or not {"claim_id", "claim"} <= set(header):
        raise ValueError("claims TSV requires unique headings including claim_id and claim")
    offsets = [0]
    for line in manuscript.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    joined = {}
    for claim in table:
        if None in claim or None in claim.values():
            raise ValueError("malformed claims TSV")
        cid, quote = claim["claim_id"].strip(), claim["claim"].strip()
        if not cid or not quote or cid in joined:
            raise ValueError("missing claim text or invalid claim ID")
        if claim.get("disposition") == "withdrawn":
            joined[cid] = {"location": "withdrawn"}
            continue
        start = manuscript.find(quote)
        if start < 0 or manuscript.find(quote, start + 1) != -1:
            joined[cid] = {"location": "absent" if start < 0 else "repeated"}
            continue
        end = start + len(quote)
        indices = []
        for i, row in enumerate(rows):
            pos = offsets[row["line"]-1] + row["column"]-1
            if start <= pos and pos + len(row["raw"]) <= end:
                indices.append(i)
        joined[cid] = dict(location="exact", link_indices=indices)
    return joined


def audit(root, config):
    root = root.resolve(strict=True)
    if not isinstance(config, dict) or set(config) - {
            "paper", "revision", "sources", "aliases", "entities", "claim_id", "claims_file"}:
        raise ValueError("invalid audit specification")
    path = config["paper"]
    text, version = read(root, path)
    report = dict(paper=path, sha256=version, claim_id=config.get("claim_id"),
                  semantic_review_required=True)
    for key in ("aliases", "entities"):
        mapping = config.get(key, {})
        if not isinstance(mapping, dict):
            raise ValueError(f"{key} must be a mapping")
        for k, values in mapping.items():
            if not k.strip() or not terms(values):
                raise ValueError(f"invalid {key} entry")
    if "sources" in config:
        if not isinstance(config["sources"], list):
            raise ValueError("sources must be an array")
        records, report["sources"] = index(root, config["sources"])
        if not records:
            raise ValueError("no sources")
        report["paper_links"] = list(link(text, path, records, config.get("aliases", {}),
                                          config.get("entities")))
    if "revision" in config:
        name = config["revision"]
        revision, report["revision_sha256"] = read(root, name)
        report["revision"] = name
        if "sources" in config:
            report["revision_links"] = list(link(revision, name, records, config.get("aliases", {}),
                                          config.get("entities")))
        report["changes"] = compare(text, revision, config.get("entities", {}))
        if "sources" in config:
            def bound(rows):
                return Counter((row["raw"], row["unit"], row["links"][0]["run"],
                                row["links"][0]["pointer"], tuple(row["links"][0]["anchors"]))
                               for row in rows if row["status"] == "candidate")
            old, new = bound(report["paper_links"]), bound(report["revision_links"])
            report["link_changes"] = {
                k: [dict(raw=t, unit=u, run=r, pointer=p, anchors=list(a), occurrences=n)
                    for (t, u, r, p, a), n in diff.items()]
                for k, diff in (("lost", old-new), ("added", new-old))}
    elif "sources" not in config:
        raise ValueError("provide sources, a revision or both")
    if "claims_file" in config:
        if "sources" not in config:
            raise ValueError("claims_file requires sources")
        ledger, report["claims_sha256"] = read(root, config["claims_file"])
        report["paper_claims"] = locate_claims(ledger, text, report["paper_links"])
        if "revision" in config:
            report["revision_claims"] = locate_claims(ledger, revision, report["revision_links"])
    for key in ("paper_links", "revision_links"):
        if key in report:
            report[key+"_summary"] = dict(Counter(x["status"] for x in report[key]))
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("spec", type=Path)
    p.add_argument("--root", type=Path, help="default: spec directory")
    args = p.parse_args()
    try:
        config = json.loads(args.spec.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
        report = audit(args.root or args.spec.parent, config)
        report["spec_sha256"] = hashlib.sha256(json.dumps(
            config, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    except (ValueError, OSError, KeyError, TypeError, ArithmeticError, csv.Error, RuntimeError) as e:
        print(f"Invalid audit input: {e}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
