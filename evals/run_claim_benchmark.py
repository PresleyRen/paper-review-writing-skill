#!/usr/bin/env python3
"""Replay a local, fixed corpus. Only compare reports with identical inputs and settings."""
import argparse
from collections import Counter
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/".agents/skills/paper-evidence-audit/scripts"))
import claim_links as cl


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def evaluate(root, case, baseline):
    paper, paper_sha = cl.read(root, case["paper"])
    text = case["quote"]
    if not text or paper.count(text) != 1:
        raise ValueError("each passage must occur exactly once in the manuscript")
    # The expected pointer and printed value are used only by the scorer.
    src = dict(path=case["result"], run="trial", scale=case["scale"], unit=case["unit"],
               labels=case.get("labels", []))
    records, receipts = cl.index(root, [src])
    found = list(cl.link(text, case["paper"], records, case.get("field_aliases", {}), case.get("entities")))
    selected = [row for row in found if cl.parse_token(row["raw"], "")[0] == Decimal(str(case["value"]))
                and row["unit"] == case["unit"]]
    if len(selected) > 1 and "occurrence" not in case:
        raise ValueError("repeated target: specify zero-based occurrence")
    row = selected[case.get("occurrence", 0)] if selected else None
    result = {"paper_sha256": paper_sha, "source_sha256": receipts["trial"]["sha256"],
              "line": paper.count("\n", 0, paper.index(text))+1, "target": row, "edits": []}
    if not any(record[3] == case["pointer"] for record in records):
        raise ValueError("missing reference pointer")
    for arm, unique in (("value_only", row and row["alternatives"] == 1),
                        ("ranked", row and row["status"] in ("candidate", "weak")),
                        ("anchored", row and row["status"] == "candidate")):
        result[arm] = ("abstain" if not unique else
                       "correct" if row["links"][0]["pointer"] == case["pointer"] else "wrong")
    for edit in case["mutations"]:
        old = edit["old"]
        if not old or old not in text or edit["new"] == old or type(edit["wrong"]) is not bool:
            raise ValueError("invalid mutation")
        revised = text.replace(old, edit["new"], 1)
        changes = cl.compare(text, revised, case.get("entities", {}))
        item = {"wrong": edit["wrong"], "relations": any(changes.values())}
        if baseline:
            literal = baseline.checker.compare_texts(text, revised)["change_count"] > 0
            risk = bool(baseline.assess(text, revised)["findings"])
            item.update(literal=literal, previous=literal or risk,
                        combined=literal or risk or item["relations"])
        result["edits"].append(item)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--clearweave", type=Path, help="Optional trusted ClearWeave scripts directory")
    parser.add_argument("--check", action="store_true", help="Fail on errors in the synthetic regression set")
    args = parser.parse_args()
    versions = {x.name:digest(x) for x in (Path(__file__), Path(cl.__file__),
                Path(sys.modules["relations"].__file__), Path(sys.modules["extract_audit_items"].__file__))}
    baseline = None
    if args.clearweave:
        sys.path.insert(0, str(args.clearweave.resolve(strict=True)))
        import clearweave_risk as baseline
        for path in (Path(baseline.__file__), Path(baseline.checker.__file__)):
            versions[path.name] = digest(path)
    cases = json.loads(args.cases.read_text(encoding="utf-8"), object_pairs_hook=cl.unique)
    if not cases:
        raise ValueError("empty corpus")
    runs = [evaluate(args.root.resolve(), case, baseline) for case in cases]
    summary = {arm: dict(Counter(r[arm] for r in runs))
               for arm in ("value_only", "ranked", "anchored")}
    edits = [e for r in runs for e in r["edits"]]
    for label, wrong in (("faults", True), ("controls", False)):
        group = [e for e in edits if e["wrong"] == wrong]
        summary[label] = dict(total=len(group), **{
            key: sum(e[key] for e in group) for key in ("relations", "literal", "previous", "combined")
            if group and key in group[0]})
    print(json.dumps(dict(corpus=digest(args.cases), tools=versions, summary=summary,
                          python=sys.version.split()[0], runs=runs), ensure_ascii=False, indent=2))
    if args.check and (any(r["anchored"] != "correct" for r in runs)
                        or not edits or any(e["relations"] != e["wrong"] for e in edits)):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
