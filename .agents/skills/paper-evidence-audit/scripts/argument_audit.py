"""Evidence chains and challenges. These are review questions, not verdicts."""

from collections import defaultdict
import re

from claim_trace import anchors, EXTERNAL, PLACE, NEG
from scientific_claims import paragraphs

CUES = {
    "question": r"\b(?:aim|hypothes\w*|investigate|whether|research question|objective)\b|是否|假设|研究问题|研究目的",
    "design": r"\b(?:protocol|randomi[sz]\w*|design|participants|sampled|trained|split|procedure|cohort)\b|协议|采样|划分|训练|设计",
    "control": r"\b(?:baseline|comparator|control|ablation|compared (?:to|with)|versus)\b|对照|基线|消融|相比",
    "result": r"\b(?:found|observed|achieved|measured|obtained|results? (?:show|indicate)\w*)\b|实测|测得|结果表明|发现",
    "boundary": r"\b(?:limited|only|limitations?|exploratory|restricted|retrospective)\b|局限|仅限|不能|未能|不支持|探索性|不外推",
    "intervention": r"\b(?:intervention|randomi[sz]ed|ablat\w*|controlled trial)\b|干预|消融|随机分配",
    "uncertainty": r"\b(?:confidence interval|bootstrap|standard error|permutation test|credible interval)\b|置信区间|重采样|置换检验",
}
REQUIREMENTS = {
    "comparison": ("control", "用同一指标、划分和预算核对最强对照及差值。"),
    "mechanism": ("intervention", "找能区分机制与替代解释的干预或对照。"),
    "generalization": ("boundary", "核对跨样本、跨场景的验证范围和失败子组。"),
    "uncertainty": ("uncertainty", "核对统计单位、检验和区间是否支持这一强度。"),
}
GENERIC = set(
    "study article paper analysis present propose approach different research evaluate evaluation provide demonstrate can predict used use performance score finding task experiment based also more than".split()
)


def audit(lines, statements, rows, gates):
    roles = defaultdict(set)
    index = defaultdict(list)

    def add(role, line, text):
        roles[role].add(line)
        for k in anchors(text) - GENERIC:
            if len(index[k]) < 128:
                index[k].append((role, line))

    tables = {r["line"] for r in rows if "table" in r}
    for section, block in paragraphs(lines, tables):
        for n, _, text in block:
            if PLACE.search(text) or EXTERNAL.search(text):
                continue
            for role, pattern in CUES.items():
                if re.search(pattern, text, re.I):
                    add(role, n, text)
    for r in rows:
        if r.get("table"):
            add("table", r["line"], r.get("row", "") + " " + r.get("header", ""))
    for s in statements:
        if s["trace"]["status"] in ("located", "partial", "comparison"):
            add("measurement", s["line"], s["sentence"])
    chains = []
    for i, s in enumerate(statements):
        text = s["sentence"]
        if s["trace"]["status"] in {"placeholder", "external_or_excluded", "planned", "question"}:
            continue
        if (
            s["section"] not in ("abstract", "conclusion", "introduction")
            and not set(s["tags"]) & REQUIREMENTS.keys()
        ):
            continue
        hits = defaultdict(set)
        for term in sorted(anchors(text) - GENERIC)[:48]:
            for role, line in index.get(term, ()):
                if not s["line"] <= line <= s["end_line"]:
                    hits[role, line].add(term)
        support = defaultdict(list)
        for (role, line), terms in sorted(hits.items(), key=lambda p: (-len(p[1]), p[0])):
            if len(support[role]) < 3:
                support[role].append(dict(line=line, shared=sorted(terms)))
        measures = s["trace"]["measurements"]
        questions = []
        if (
            not NEG.search(text)
            and "negative" not in s["tags"]
            and not re.search("不支持|未证实|不宣称|未使用|不外推", text)
        ):
            for tag, (role, action) in REQUIREMENTS.items():
                if tag in s["tags"]:
                    questions.append(
                        dict(role=role, action=action, locations=support.get(role, []))
                    )
            if (
                questions
                and not measures
                and not support.get("measurement")
                and not support.get("table")
            ):
                questions.append(
                    dict(role="measurement", action="未定位同主题测量。回查图表、证明或原始实验。")
                )
            for gate in gates:
                if any(m["source"] == gate["source"] for m in measures):
                    questions.append(
                        dict(
                            role="decision",
                            source=gate["source"],
                            action="对应实验有停止或未通过项，复核正向主张。",
                        )
                    )
        chains.append(
            dict(
                statement=i,
                line=s["line"],
                links=dict(support),
                questions=questions,
                measurement_indices=[m["value_index"] for m in measures],
            )
        )
    return dict(
        roles={k: sorted(v) for k, v in roles.items()},
        chains=chains,
        unlocated=[r for r in CUES if not roles.get(r)],
        scope="同词或同指标只供回查。未定位不能推断未做，候选不能证明因果或科学有效性。",
    )
