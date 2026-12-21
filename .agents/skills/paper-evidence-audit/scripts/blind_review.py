#!/usr/bin/env python3
"""Seal one manuscript's ranked predictions, then check an evidence-backed human scoring sheet."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def load(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 4 * 1024 * 1024:
        raise ValueError("use a small, physical UTF-8 file")
    text = path.read_bytes().decode("utf-8")
    if not text.strip():
        raise ValueError("empty input")
    return text


def seal(draft, predictions, count, path):
    rows = predictions.splitlines()
    if (
        not 1 <= count <= 100
        or len(rows) != count
        or len(set(map(str.strip, rows))) != count
        or not all(r.strip() for r in rows)
    ):
        raise ValueError("expected the fixed number of distinct, nonblank prediction lines")
    body = json.dumps(
        dict(version=1, draft=sha(draft), predictions=[sha(r) for r in rows]), sort_keys=True
    )
    with os.fdopen(os.open(path, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600), "wb") as stream:
        stream.write(body.encode())
    return sha(body)


def compare(receipt, pin, draft, predictions, reports, revision, sheet):
    if sha(receipt) != pin:
        raise ValueError("receipt changed")
    locked = json.loads(receipt)
    expected = [sha(r) for r in predictions.splitlines()]
    if locked != dict(version=1, draft=sha(draft), predictions=expected):
        raise ValueError("inputs differ from sealed version")
    if len({draft.strip(), reports.strip(), revision.strip()}) != 3:
        raise ValueError("provide distinct versions and the actual first-round reports")
    rows = json.loads(sheet)
    if not isinstance(rows, list) or len(rows) != len(expected):
        raise ValueError("include all ranks, including misses")
    matches, changes = Counter(), Counter()
    used = set()
    for i, row in enumerate(rows, 1):
        if (
            not isinstance(row, dict)
            or row.get("rank") != i
            or not isinstance(row.get("reason"), str)
            or not row["reason"].strip()
        ):
            raise ValueError(f"rank {i}: expected a reason in ranking order")
        label = row.get("match")
        change = row.get("revision")
        if label not in ("direct", "partial", "miss") or change not in (
            "changed",
            "retained",
            "unclear",
        ):
            raise ValueError(f"rank {i}: invalid judgment")
        quote = row.get("report", "")
        if label != "miss":
            if not isinstance(quote, str) or len(quote.strip()) < 10 or quote not in reports:
                raise ValueError(f"rank {i}: locate this issue in the first-round reports")
            if label == "direct" and quote.strip() in used:
                raise ValueError("avoid double counting the same reviewer request")
            if label == "direct":
                used.add(quote.strip())
        before = row.get("before", "")
        after = row.get("after", "")
        if not isinstance(before, str) or len(before.strip()) < 8 or before not in draft:
            raise ValueError(f"rank {i}: missing draft locator")
        if change != "unclear":
            if not isinstance(after, str) or len(after.strip()) < 8 or after not in revision:
                raise ValueError(f"rank {i}: missing revision locator")
            if change == "changed" and (after.strip() in draft or before.strip() == after.strip()):
                raise ValueError(f"rank {i}: supply a new passage")
            if change == "retained" and before != after:
                raise ValueError(f"rank {i}: use the identical retained passage")
        matches[label] += 1
        changes[change] += 1
    return dict(
        predictions=len(rows),
        matches=dict(matches),
        revision=dict(changes),
        receipt=pin,
        reports=sha(reports),
        revised=sha(revision),
        judgments=sha(sheet),
        scope="Manual adjudication. Passage presence does not establish scientific validity or causality.",
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["seal", "compare"])
    for k in ("draft", "predictions", "receipt"):
        p.add_argument("--" + k, type=Path, required=True)
    p.add_argument("--count", type=int, default=4)
    p.add_argument("--pin")
    for k in ("reports", "revision", "sheet"):
        p.add_argument("--" + k, type=Path)
    a = p.parse_args()
    try:
        draft, pred = load(a.draft), load(a.predictions)
        if a.mode == "seal":
            print(seal(draft, pred, a.count, a.receipt))
        else:
            if not (a.pin and a.reports and a.revision and a.sheet):
                p.error("need --pin --reports --revision --sheet")
            print(
                json.dumps(
                    compare(
                        load(a.receipt),
                        a.pin,
                        draft,
                        pred,
                        load(a.reports),
                        load(a.revision),
                        load(a.sheet),
                    ),
                    indent=2,
                )
            )
    except (OSError, TypeError, ValueError, RecursionError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
