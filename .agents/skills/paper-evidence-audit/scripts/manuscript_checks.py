"""Conservative cross-section questions and offline venue prompts. No network access."""

from collections import defaultdict
import re


# Short, dated reminders. Always reopen the journal's current instructions.
JOURNALS = {
    "applied intelligence": (
        "10489",
        "面向智能系统的方法创新和实际复杂问题，说明综述带来的新决策依据及其证据边界。",
    ),
    "computing": (
        "607",
        "范围包含综述。向计算机系统读者解释方法适用条件、执行代价与可复核的比较。",
    ),
}
SECTION = re.compile(
    r"^\s*(?:\\begin\{(abstract)\}|\\(?:sub)*section\*?\{([^}]+)\}|#{1,6}\s+(.+))", re.I
)
NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)"
COUNT = re.compile(
    rf"(?<![\w.,/+-])({NUMBER})\s+"
    r"(?:(?:identified|working|included|enrolled|frozen)\s+)*"
    r"((?:report|study|patient|task|test|training|public-test)\s+families|"
    r"(?:primary\s+)?reports?(?:\s+records?)?|"
    r"(?:(?:public-test|test|training|validation|eligible)\s+)?"
    r"(?:families|participants|patients|datasets|trials|tasks|settings|samples|queries|subjects|studies))\b",
    re.I,
)
FRACTION = re.compile(rf"(?<![\w.,/+-])({NUMBER})\s*/\s*({NUMBER})(?![\w/]|\.\d)")
END = re.compile(
    r"^\s*(?:\\(?:begin\{thebibliography\}|bibliography\{)|#+\s+References\b)", re.I
)


SUMMARY = {"abstract", "summary", "摘要", "conclusion", "conclusions", "结论"}


def observations(lines):
    section = ""
    tex = any(re.search(r"\\(?:begin\{|section\*?\{)", s) for s in lines)
    for line, raw in enumerate(lines, 1):
        text = re.split(r"(?<!\\)%", raw, maxsplit=1)[0] if tex else raw
        if text.strip().startswith(r"\end{abstract}"):
            section = ""
        if END.match(text):
            break
        heading = SECTION.match(text)
        if heading:
            section = next(group for group in heading.groups() if group).strip()
        if not section:
            continue
        for match in COUNT.finditer(text):
            label = " ".join(match[2].lower().split())
            if label.startswith("primary report"):
                label = "primary reports"
            elif label.startswith("report record"):
                label = "reports"
            if label == "families" and "identified" in match[0].lower():
                label = "report families"
            if re.search(
                r"\b(?:from|among|within|of)\s*$", text[: match.start()], re.I
            ):
                label = "subset " + label
            yield label, match[1].replace(",", ""), section, line
        for match in FRACTION.finditer(text):
            pair = tuple(x.replace(",", "") for x in match.groups())
            if pair[1] != "0":
                yield "fraction", pair, section, line


def cross_section(lines):
    """Ask about differing counts, without assuming that populations coincide.

    For paired fractions, cancel identical fractions first. Two distinct
    denominators may both be intentional. Compare only unmatched pairs.
    """
    records = defaultdict(dict)
    for label, value, section, line in observations(lines):
        if label == "fraction":
            # Treat a paragraph and a later figure caption as separate panels.
            section = (section, line)
        records[label].setdefault(section, {}).setdefault(value, line)

    def heading(section):
        return section[0] if isinstance(section, tuple) else section

    questions = []
    for label, groups in records.items():
        for section, refs in groups.items():
            title = heading(section)
            summary = title.lower() in SUMMARY
            supplement = re.search(
                r"supplement|availability|appendix|附录|补充", title, re.I
            )
            if not (summary or supplement):
                continue
            body = {}
            for key, candidates in groups.items():
                other = heading(key)
                if other == title or re.search(
                    r"supplement|availability|appendix|附录|补充", other, re.I
                ):
                    continue
                if other.lower() in SUMMARY:
                    continue
                for candidate, position in candidates.items():
                    body.setdefault(candidate, position)
            for value, line in refs.items():
                if value in body:
                    continue
                if label == "fraction":
                    others = set()
                    for other_title, pairs in groups.items():
                        if (
                            heading(other_title) == title
                            or not refs.keys() & pairs.keys()
                        ):
                            continue
                        # One common ratio anchors the panel. Pair only one residual on each side.
                        left, right = (
                            refs.keys() - pairs.keys(),
                            pairs.keys() - refs.keys(),
                        )
                        if len(left) == len(right) == 1 and value in left:
                            v = next(iter(right))
                            if v in body and (v[0] == value[0] or v[1] == value[1]):
                                others.add(v)
                else:
                    # Avoid inferring which subgroup is the total.
                    if len(refs) != 1:
                        continue
                    others = set(body)
                    if summary and len(others) > 1:
                        # A separately restated total can anchor a question in a mixed cohort.
                        others = {
                            v
                            for v in others
                            if any(
                                v in group
                                and re.search(
                                    r"supplement|appendix|附录|补充", heading(k), re.I
                                )
                                for k, group in groups.items()
                            )
                        }
                if len(others) != 1:
                    continue
                other = next(iter(others))
                questions.append(
                    dict(
                        unit=label,
                        line=line,
                        section=title,
                        value=value,
                        other_line=body[other],
                        other_value=other,
                        status="check_scope",
                    )
                )
    return questions


def front_matter(lines, venue):
    entry = JOURNALS.get((venue or "").strip().casefold())
    if not entry:
        return {}
    journal, focus = entry
    url = "https://link.springer.com/journal/" + journal
    result = dict(
        guide=url + "/submission-guidelines",
        scope=url + "/aims-and-scope",
        checked="2026-12-21",
        focus=focus,
        policy_verified=False,
    )
    text = "\n".join(re.split(r"(?<!\\)%", line, maxsplit=1)[0] for line in lines)
    abstract = re.search(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", text, re.S)
    keywords = re.search(r"\\keywords\{([^{}]+)\}", text)
    count = None
    terms = None
    if abstract:
        body = abstract[1].split(r"\keywords", 1)[0]
        body = re.sub(r"\\(?:textit|textbf|emph)\{([^{}]*)\}", r"\1", body)
        if body.strip() and not re.search(r"\\[a-zA-Z]|\$", body):
            count = len(body.split())
    if keywords and not re.search(r"\\(?!and\b)[A-Za-z]", keywords[1]):
        terms = len([v for v in re.split(r"\\and\b|[;,]", keywords[1]) if v.strip()])
    for item, value, low, high in (
        ("abstract_words", count, 150, 250),
        ("keywords", terms, 4, 6),
    ):
        result[item] = dict(
            value=value,
            bounds=[low, high],
            status=(
                "unparsed"
                if value is None
                else "within_range"
                if low <= value <= high
                else "check_range"
            ),
        )
    return result


def paired_scores(root, sources):
    """Recompute joint outcomes from two complete panels. Do not infer treatment order."""
    from evidence_sources import decode, digest, eligible, local, read_result

    panels = {}
    for name, metadata in sources.items():
        if metadata.get("origin") == "digest_only":
            continue
        if not name.startswith("p1:") or not name.lower().endswith(".json"):
            continue
        if not re.search(
            r"(?:^|[-_./:])(?:scores?|results?|metrics)(?:[-_.]|$)", name, re.I
        ):
            continue
        raw = read_result(local(root, name[3:]))
        if digest(raw) != metadata["sha256"]:
            raise ValueError("score source changed during review")
        data = decode(raw)
        if not isinstance(data, dict) or "per_task" not in data:
            continue
        if not eligible(data, False) or not isinstance(data["per_task"], list):
            return {"status": "ineligible_panel"}
        panel = {}
        for item in data["per_task"]:
            if not isinstance(item, dict) or not eligible(item, False):
                return {"status": "incomplete_panel"}
            key = item.get("task_id")
            event = item.get("TaskSuccess", item.get("success"))
            if "success" in item and "TaskSuccess" in item and event != item["success"]:
                return {"status": "ambiguous_rows"}
            if (
                type(key) not in (int, str)
                or not str(key).strip()
                or key in panel
                or type(event) not in (int, bool)
                or event not in (0, 1)
            ):
                return {"status": "ambiguous_rows"}
            panel[key] = (int(event), item.get("RecoverySuccess"))
        panels[name] = panel
        if len(panels) > 2:
            return {"status": "multiple_panels"}
    if len(panels) != 2:
        return {}
    a, b = sorted(panels)
    left, right = panels[a], panels[b]
    if not left or left.keys() != right.keys():
        return {"status": "unmatched_tasks"}
    first = {k for k, v in left.items() if v[0]}
    second = {k for k, v in right.items() if v[0]}
    result = dict(
        status="paired_counts_only",
        sources=[a, b],
        n=len(left),
        successes=[len(first), len(second)],
        both=len(first & second),
        first_only=len(first - second),
        second_only=len(second - first),
        neither=len(left) - len(first | second),
    )
    for label, rows, gain in (
        ("first", left, first - second),
        ("second", right, second - first),
    ):
        if all(type(v[1]) in (int, bool) and v[1] in (0, 1) for v in rows.values()):
            recovered = {k for k, v in rows.items() if v[1]}
            result[label + "_recovery"] = dict(
                count=len(recovered), same_members_as_gain=recovered == gain
            )
    return result
