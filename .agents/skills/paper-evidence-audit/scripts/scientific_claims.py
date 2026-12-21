"""Sentence inventory with traceable, deliberately limited evidence judgments."""

from __future__ import annotations

from collections import Counter, defaultdict
from bisect import bisect_right
import re

from relations import BOUNDARY

SECTIONS = {
    "abstract": r"abstract|摘要",
    "introduction": r"introduction|contribution|引言|贡献",
    "results": r"result|evaluation|finding|结果|评估|实证",
    "conclusion": r"conclusion|discussion|limitations?|summary|结论|讨论|局限",
}
# A tag selects a question. It never proves that the author asserts the positive.
LENSES = {
    "negative": (
        r"\b(?:no|not(?! only)|cannot|never|fails?|failed|neither|without)\b|没有|不能|未能|并非|不支持",
        "保留否定与失败条件，区分未检出和等效。",
    ),
    "mechanism": (
        r"\b(?:cause[ds]?|due to|driven by|attribut\w* to|because|mechanism)\b|导致|归因|机制",
        "需要隔离该因素的干预或排除替代解释。",
    ),
    "generalization": (
        r"\b(?:all|always|universally|generaliz\w*|robust\w*|guarantees?)\b|泛化|所有|稳健|总是",
        "查覆盖范围、分布外样本与失败子组。",
    ),
    "theory": (
        r"\b(?:prove[ds]?|theorem|necessary|sufficient|optimal|lower bound)\b|定理|证明|必要条件|充分条件",
        "查假设、证明步骤及边界反例。",
    ),
    "novelty": (
        r"\b(?:first|novel|introduce|propose|new benchmark)\b|首次|提出|创新",
        "与最接近工作的具体能力对照。",
    ),
    "uncertainty": (
        r"\b(?:significan\w*|uncertainty|confidence interval|equivalen\w*)\b|显著|等效|置信区间",
        "查统计单位、配对、不确定性和多重检验。",
    ),
    "comparison": (
        r"\b(?:better|higher|lower|faster|beats?|versus|compared|outperform\w*|improv\w*|reduces?|wins?|increase\w*)\b|提升|优于|高于|低于|超过|减少|降低",
        "查强基线、同条件、预算和效应量。",
    ),
    "limitation": (
        r"\b(?:only|limited|limitation\w*|exploratory|retrospective|post.hoc)\b|仅限|探索性|事后|局限",
        "检查摘要和结论是否保留范围限制。",
    ),
}
HEAD = re.compile(
    r"^(?:#+\s+(.+)|\\(?:sub)*section\*?\{([^}]*)\}|\\begin\{(abstract)\}|\*\*(Abstract)\*\*|(?:abstract|摘要)\s*[:：])",
    re.I,
)


def paragraphs(lines, table_lines):
    """Join wrapped prose without losing source line/column offsets."""
    section = "other"
    block = []
    fenced = front = False
    for n, text in enumerate(lines, 1):
        t = text.strip()
        title = HEAD.match(t)
        if n == 1 and t == "---":
            front = True
        fence = t.startswith(("~~~", "```"))
        if fence:
            fenced = not fenced
        stop = t.startswith((r"\end{abstract}", r"\bibliography", r"\begin{thebibliography}"))
        skip = (
            fence
            or fenced
            or n in table_lines
            or t.startswith(
                (
                    "%",
                    "|",
                    r"\begin{table",
                    r"\end{table",
                    r"\label{",
                    r"\documentclass",
                )
            )
            or not t
        )
        if skip or title or stop or (front and not text.startswith(" ")):
            if block:
                yield section, block
            block = []
        if front and n > 1 and t == "---":
            front = False
            section = "other"
            continue
        if stop:
            section = "other"
            continue
        if skip:
            continue
        if title:
            label = next((v for v in title.groups() if v), "abstract")
            if re.match(r"^(?:references|bibliography|参考文献)(?:\s*[\[(（]|$)", label, re.I):
                break
            if not (
                t.startswith(("###", r"\sub"))
                and not any(re.search(p, label, re.I) for p in SECTIONS.values())
            ):
                section = next(
                    (k for k, p in SECTIONS.items() if re.search(p, label, re.I)),
                    "other",
                )
            t = t[title.end() :].strip()
            if t in ("", "|", ">"):
                continue
        elif front and not text.startswith(" "):
            section = "other"
            continue
        if front and section != "abstract":
            continue
        if re.fullmatch(r"(?:日期\s*[:：]\s*)?\d{4}-\d{2}-\d{2}[。.；;]?", t):
            continue
        block.append((n, text.index(t), t))
    if block:
        yield section, block


def inventory(lines, rows, claims):
    by_line = defaultdict(list)
    tables = set()
    for i, row in enumerate(rows):
        if "table" in row:
            tables.add(row["line"])
        else:
            by_line[row["line"]].append((i, row["column"] - 1))
    directions = {x["line"]: x for x in claims}
    items = []
    coverage = Counter()
    for section, block in paragraphs(lines, tables):
        offsets = []
        size = 0
        for n, col, t in block:
            offsets.append(size)
            size += len(t) + 1
        text = " ".join(t for _, _, t in block)
        lo = 0
        for end in [m.end() for m in BOUNDARY.finditer(text)] + [len(text)]:
            start = lo
            lo = end
            raw = text[start:end]
            sentence = raw.strip()
            if re.fullmatch(r"(?:日期\s*[:：]\s*)?\d{4}-\d{2}-\d{2}[。.；;]?", sentence):
                continue
            if not sentence or not re.search(r"[a-zA-Z\u4e00-\u9fff]", sentence):
                continue
            start += len(raw) - len(raw.lstrip())
            first = bisect_right(offsets, start) - 1
            last = bisect_right(offsets, start + len(sentence) - 1) - 1
            a, b = block[first][0], block[last][0]
            indices = [
                i
                for j in range(first, last + 1)
                for i, col in by_line[block[j][0]]
                if start <= offsets[j] + col - block[j][1] < end
            ]
            direct = directions.get(a) if a == b else None
            tags = [k for k, (pattern, _) in LENSES.items() if re.search(pattern, sentence, re.I)]
            if section == "other" and not (
                indices
                or tags
                or direct
                or re.search(
                    r"achiev|evaluat|measur|reported|measured|测量|报告|实测",
                    sentence,
                    re.I,
                )
            ):
                continue
            coverage[section] += 1
            verdict = "design_review"
            if direct:
                verdict = direct["verdict"]
            elif indices:
                statuses = {rows[i]["verdict"] for i in indices}
                if "value_conflict" in statuses:
                    verdict = "value_conflict"
                elif "missing_source" in statuses:
                    verdict = "evidence_gap"
                elif statuses == {"consistent_value"}:
                    verdict = "values_only"
                else:
                    verdict = "unresolved_scope"
            items.append(
                dict(
                    section=section,
                    line=a,
                    end_line=b,
                    column=block[first][1] + start - offsets[first] + 1,
                    sentence=sentence,
                    tags=tags,
                    value_indices=indices,
                    verdict=verdict,
                    evidence=direct["evidence"] if direct else [],
                    actions=[LENSES[k][1] for k in tags]
                    or ["对照原文定义、方法和支持该句的实验或证明。"],
                )
            )
    return items, dict(
        sentences=dict(coverage),
        unseen_sections=sorted(set(SECTIONS) - coverage.keys()),
        verdicts=dict(Counter(x["verdict"] for x in items)),
    )


def relevant_checks(rows, report):
    """Follow dependencies, including a failed inner calculation behind a matching total."""
    checks = []
    seen = set()
    stack = [
        (r["links"][0]["source"], r["links"][0]["pointer"])
        for r in rows
        if r["status"] == "candidate"
    ]
    while stack:
        src, ptr = stack.pop()
        if (src, ptr) in seen:
            continue
        seen.add((src, ptr))
        calculation = report.get("arithmetic", {}).get(src, {}).get(ptr)
        if calculation:
            checks.append(calculation)
            stack.extend((src, v) for v in calculation["inputs"] + calculation["weights"])
    return checks
