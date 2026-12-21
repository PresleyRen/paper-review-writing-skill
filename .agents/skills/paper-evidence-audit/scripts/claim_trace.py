"""Local sentence-to-measurement traces and conservative scope questions."""

from table_schema import key, column_names
from collections import Counter, defaultdict
import re

# The left side is a stronger assertion. Neither pattern establishes an error.
RULES = {
    "Association": (
        r"\b(?:caus(?:es?|ed)|leads? to|led to|driven by|due to)\b|导致|造成|归因于",
        r"\b(?:correlat\w*|associated with|observational|association)\b|相关性?|观察性",
        "相关能否支持因果归因",
    ),
    "Equivalence": (
        r"\b(?:equivalent|equivalence|identical|equal)\b|等效|完全相同",
        r"\b(?:not (?:statistically )?significant|non-?significant|insignificant|no significant)\b|无显著|不显著",
        "等效是否有预设界值与检验",
    ),
    "Scope": (
        r"\b(?:all|every|always|universally)\b|所有|全部|均能|普遍",
        r"\b(?:subset|some|only(?! (?:a |an )?(?:correlation|association)\b)|limited to|several|selected)\b|部分|仅在|只在|仅限",
        "总体断言是否遗漏适用条件",
    ),
    "Missing": (
        r"\b(?:not (?:reported|performed|implemented)|never reported)\b|未报告|未执行",
        r"\b(?:not extracted|not collected|did not extract|not coded)\b|未提取|未单独提取",
        "未提取能否推断原研究未报告或未执行",
    ),
    "Planned": (
        r"\b(?:we (?:evaluated|verified|tested|measured|found)|results show|achieved|demonstrated)\b|实测|实验表明|已经验证",
        r"\b(?:plan to|will (?:evaluate|test|measure)|proposed experiment|pending results|not yet evaluated)\b|拟验证|计划|待实测",
        "计划是否已转为同版本的实测",
    ),
}
UP = r"\b(?:higher|increase[ds]?|raise[ds]?|grew|improve[ds]?)\b|提高|提升|上升|增加"
DOWN = r"\b(?:lower(?:ed|s)?|reduce[ds]?|decrease[ds]?|fell|declined?)\b|降低|下降|减少"
NEG = re.compile(
    r"\b(?:no|not|never|cannot|without|might|could|may|if|whether|would)\b|未能|并非|无法|不能|不代表|不意味着|假设|可能",
    re.I,
)
PLACE = re.compile(r"\[(?:TBD(?:_\w+)?|(?:CITATION|RESULT|DETAIL) NEEDED)\]", re.I)
EXTERNAL = re.compile(
    r"\b(?:do not (?:insert|use|treat)|prior work|previously reported|according to)\b|et al\.|\[(?:P?\d+)(?:[,\s–-]+\d+)*\]|\\cite\w*\{|前人|已有研究|不得作为",
    re.I,
)
STOP = set(
    "a an the we this that our their all only some every from to is are and on in of for with by was were as has have had at over after before than found measured reported results result show shows method model using across based study data dataset datasets set test system proposed report higher lower increase increased improve improved reduce reduced significant equivalent different more less".split()
)
CJK = r"成功率|失败率|准确率|召回率|精度|错误率|延迟|成本|覆盖率|正确率|内存|分数|性能|误报率|样本量|吞吐量"


def anchors(text):
    return {
        s.lower().removesuffix("s")
        for s in re.findall(r"[A-Za-z][A-Za-z0-9_-]*|" + CJK, text)
        if s.lower() not in STOP and len(s) > 1
    }


def semantic_checks(statements):
    """Compare assertion and evidence locations with shared concepts. Never vote."""
    rules = dict(
        RULES,
        Direction=(UP, DOWN, "同一指标的变化方向是否一致"),
        Reverse=(DOWN, UP, "同一指标的变化方向是否一致"),
    )
    index = defaultdict(list)
    requests = []
    for s in statements:
        text = s["sentence"]
        if PLACE.search(text) or EXTERNAL.search(text) or text.rstrip().endswith(("?", "？")):
            continue
        terms = anchors(text)
        if not terms:
            continue
        for k, (strong, weak, _) in rules.items():
            if s["section"] in ("abstract", "conclusion", "introduction"):
                m = re.search(strong, text, re.I)
                if m and not NEG.search(text[: m.start()]) and not re.search(weak, text, re.I):
                    requests.append((s, terms, k))
            if s["section"] in ("results", "other", "conclusion") and re.search(weak, text, re.I):
                if k in ("Direction", "Reverse") and NEG.search(text):
                    continue
                for word in terms:
                    index[k, word].append(s)
    checks = []
    for s, terms, k in requests:
        options = Counter()
        for word in sorted(terms):
            for other in index[k, word]:
                if other["section"] != s["section"]:
                    options[other["line"], other["sentence"]] += 1
        for (n, t), size in options.most_common(2):
            shared = sorted(terms & anchors(t))
            if not shared or (
                size < 2
                and not (
                    re.fullmatch(CJK, shared[0])
                    or shared[0]
                    in {
                        "recall",
                        "latency",
                        "precision",
                        "accuracy",
                        "cost",
                        "throughput",
                        "score",
                        "detector",
                        "mortality",
                        "error",
                        "coverage",
                        "f1",
                    }
                )
            ):
                continue
            checks.append(
                dict(
                    kind="Direction" if k == "Reverse" else k,
                    line=s["line"],
                    other_line=n,
                    sentence=s["sentence"],
                    other_sentence=t,
                    shared=shared,
                    question=rules[k][2],
                    status="check_scope",
                )
            )
    return checks


def trace(statements, rows, report):
    """Each pointer addresses one measured value only. Expose every unresolved part."""
    total = Counter()
    # Index unambiguous cells by the printed method and metric, not just their value.
    cells = defaultdict(list)
    for i, r in enumerate(rows):
        if r.get("table") and r.get("row") and r.get("header"):
            for name in column_names(r["header"]):
                cells[key(r["row"]), name].append(i)
    for s in statements:
        text = s["sentence"]
        blocked = None
        if PLACE.search(text):
            blocked = "placeholder"
        elif EXTERNAL.search(text):
            blocked = "external_or_excluded"
        elif re.search(RULES["Planned"][1], text, re.I):
            blocked = "planned"
        elif text.rstrip().endswith(("?", "？")):
            blocked = "question"
        weak_leads = []
        facts = []
        missing = []
        for i in s["value_indices"]:
            r = rows[i]
            if (
                blocked
                or r["status"] not in ("candidate", "weak")
                or len(r["links"]) != 1
                or r.get("conflicting_declarations")
                or r.get("method_group")
                or r.get("excluded")
                or r["verdict"] == "value_conflict"
            ):
                missing.append(i)
                continue
            ref = r["links"][0]
            src = ref["source"]
            if (
                len(ref.get("same_record", [])) == 1
                and not r.get("definition")
                and not any(
                    ref.get(k)
                    for k in (
                        "field_terms",
                        "anchors",
                        "version_matches",
                        "adjacent",
                        "explicit_selection",
                        "linked_in_line",
                        "statistical_scope",
                        "row_key_match",
                    )
                )
            ):
                weak_leads.append(
                    dict(
                        value_index=i, source=src, pointer=ref["pointer"], reason="single_companion"
                    )
                )
                missing.append(i)
                continue
            if r["status"] == "weak":
                weak_leads.append(
                    dict(value_index=i, source=src, pointer=ref["pointer"], reason="value_only")
                )
                missing.append(i)
                continue
            # A positional index is not a declared trial identity. Require manual review.
            if (
                re.search(r"\btrial\s+\d+\b", text, re.I)
                and ref["pointer"].split("/")[-1].isdigit()
                and not r.get("definition")
            ):
                weak_leads.append(
                    dict(value_index=i, source=src, pointer=ref["pointer"], reason="index_scope")
                )
                missing.append(i)
                continue
            facts.append(
                dict(
                    value_index=i,
                    source=src,
                    source_sha256=report["sources"][src]["sha256"],
                    pointer=ref["pointer"],
                    source_value=ref["source_value"],
                    scale=ref["scale"],
                    raw=r["raw"],
                    unit=r["unit"],
                    strength=r["status"],
                    verdict=r["verdict"],
                    competing=ref.get("competing_count", 0),
                )
            )
        table_refs = []
        if not blocked and not facts and not missing and not s["evidence"]:
            tokens = set(re.findall(r"[a-zA-Z][\w.-]*\b|[\u4e00-\u9fff]+", text))
            methods = {
                key(token) for token in tokens if len(token) > 1 and token.lower() not in STOP
            }
            metrics = {name for t in tokens for name in column_names(t)}
            for method in sorted(methods):
                candidates = {i for metric in metrics for i in cells.get((method, metric), ())}
                if len(candidates) != 1:
                    continue
                i = candidates.pop()
                row = rows[i]
                if (
                    row["status"] != "candidate"
                    or len(row["links"]) != 1
                    or row.get("excluded")
                    or row.get("conflicting_declarations")
                    or row.get("method_group")
                    or row["verdict"] == "value_conflict"
                ):
                    continue
                link = row["links"][0]
                table_refs.append(
                    dict(
                        value_index=i,
                        line=row["line"],
                        table=row["table"],
                        method=row["row"],
                        metric=row["header"],
                        source=link["source"],
                        pointer=link["pointer"],
                        source_sha256=report["sources"][link["source"]]["sha256"],
                    )
                )
        status = blocked or (
            "partial"
            if missing and facts
            else "weak_only"
            if weak_leads and not facts and len(weak_leads) == len(missing)
            else "located"
            if facts
            else "unresolved"
            if missing
            else "comparison"
            if s["evidence"]
            else "table_context"
            if table_refs
            else "no_direct_number"
        )
        s["trace"] = dict(
            status=status,
            measurements=facts,
            pending_indices=missing,
            weak_leads=weak_leads,
            table_context=table_refs,
        )
        total[status] += 1
    return dict(total)
