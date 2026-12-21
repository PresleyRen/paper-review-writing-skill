"""Compare a manuscript with local, section-level publisher reading notes. No uploads."""

from collections import defaultdict
from datetime import date
from pathlib import Path
import re
from evidence_sources import decode, read

LIBRARY = Path(__file__).resolve().parent.parent / "references" / "journal-examples.json"


def compare_examples(lines, venue, article_type=None, library=None):
    if not venue:
        return {}
    if library is None and not LIBRARY.exists():
        return {}
    records = decode(read(library or LIBRARY, 2 * 1024 * 1024))
    if not isinstance(records, list) or not all(isinstance(x, dict) for x in records):
        raise ValueError("expected a list of journal reading notes")
    relevant = [
        x
        for x in records
        if str(x.get("journal", "")).strip().casefold() == venue.strip().casefold()
    ]
    if not relevant and not library:
        return {}
    fields = (
        "title",
        "journal",
        "doi",
        "article_type",
        "locator",
        "basis",
        "boundary",
        "action",
        "move",
        "checked",
    )
    examples = []
    moves = defaultdict(list)
    seen = set()
    # Exclude bibliography and comments when locating comparable discussion.
    body = []
    for n, line in enumerate(lines, 1):
        if re.match(
            r"^\s*(?:#+\s*(?:references|bibliography|参考文献)\b|\\(?:bibliography|begin\{thebibliography))",
            line,
            re.I,
        ):
            break
        if not line.lstrip().startswith("%"):
            body.append((n, line.casefold()))
    for item in relevant:
        if not all(isinstance(item.get(k), str) and item[k].strip() for k in fields):
            continue
        doi = item["doi"].strip().lower()
        if (
            doi in seen
            or not re.fullmatch(r"10\.\d{4,9}/[-._;()/:a-z0-9]+", doi)
            or item.get("status") != "published"
            or item.get("full_text_checked") is not True
            or item.get("doi_checked") is not True
            or item.get("retracted") is not False
            or type(item.get("year")) is not int
            or (article_type and item["article_type"].casefold() != article_type.casefold())
        ):
            continue
        checked = date.fromisoformat(item["checked"])
        if item["year"] > checked.year:
            continue
        keywords = item.get("topics")
        cues = item.get("cues")
        if not all(
            isinstance(g, list) and g and all(isinstance(t, str) and t.strip() for t in g)
            for g in (keywords, cues)
        ):
            continue

        def locations(terms):
            found = {}
            for t in terms:
                needle = t.casefold().strip()
                pattern = re.compile(r"(?<![a-z0-9])" + re.escape(needle) + r"(?![a-z0-9])")
                for n, line in body:
                    if pattern.search(line):
                        found[needle] = n
                        break
            return found

        topics = locations(keywords)
        if not topics:
            continue
        seen.add(doi)
        positions = locations(cues)
        examples.append(
            dict(
                doi=doi,
                url="https://doi.org/" + doi,
                year=item["year"],
                title=item["title"],
                checked=item["checked"],
                article_type=item["article_type"],
                locator=item["locator"],
                topics=topics,
                basis=item["basis"],
                boundary=item["boundary"],
                move=item["move"],
                action=item["action"],
                manuscript_lines=positions,
                missing_cues=[c for c in cues if c.casefold().strip() not in positions],
            )
        )
        moves[item["move"]].append(doi)
    examples.sort(key=lambda r: (-len(r["topics"]), -r["year"], r["doi"]))
    return dict(
        status="check_article_type"
        if not article_type
        else "compare"
        if examples
        else "no_matching_example",
        examples=examples,
        shared_moves={k: v for k, v in moves.items() if len(v) >= 2 and article_type},
        excluded=len(records) - len(examples),
        scope="依据本地阅读记录，词语仅用于定位。未命中须回原文查证，样本做法不构成期刊要求或引文依据。",
    )
