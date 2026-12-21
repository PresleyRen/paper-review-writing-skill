#!/usr/bin/env python3
"""Read-only author-side editorial triage and narrowly scoped evidence decisions."""

from __future__ import annotations

import argparse
from collections import Counter
from decimal import Decimal
import json
from pathlib import Path
import re
import sys

from argument_audit import audit
from auto_evidence import scan, scaled, words
from journal_examples import compare_examples
from claim_trace import semantic_checks, trace
from scientific_claims import inventory, relevant_checks
from claim_links import parse_token
from evidence_sources import digest, local, read
from manuscript_checks import cross_section, front_matter, paired_scores
from table_schema import key, column_names

VENUES = {
    "jmlr": (
        "https://www.jmlr.org/reviewer-guide.html",
        "说明相对最接近工作的实质增量、技术正确性、意义与可复现性。",
    ),
    "tmlr": (
        "https://www.jmlr.org/tmlr/acceptance-criteria.html",
        "核对主张是否有充分证据、哪些读者会从结果中学到什么。",
    ),
}
HOLD = re.compile(
    r"\b(?:not (?:yet )?(?:submission ready|ready for submission)|not for submission|do not submit)\b|暂缓投稿|禁止投稿",
    re.I,
)
PLACEHOLDER = re.compile(
    r"\[TBD_[A-Z0-9_]+\]|\b(?:TODO|TBD|FIXME)\b|\[(?:CITATION|RESULT|DETAIL) NEEDED\]|\\(?:todo|fixme)\b|\?\?(?!\?)",
    re.I,
)
RISKS = [
    (
        r"\b(?:causes?|caused|proves?|guarantees?|always|universally|all datasets)\b|导致|证明了|所有场景",
        "核对因果或普遍性结论所需的干预、适用范围与反例。",
    ),
    (
        r"\b(?:significantly|statistically significant|p\s*[<≤])|显著(?:提升|降低|优于)",
        "核对独立统计单位、配对、不确定性、检验方法与多重比较。",
    ),
    (
        r"\b(?:outperform(?:ed|s|ing)?|state.of.the.art|more efficient|faster than|superior to)\b|优于|超越",
        "列出比较对象、数据划分、预算、指标方向与最强常规基线。",
    ),
]
# A narrowly specified comparative assertion. Negation, qualifiers, and
# comparisons across incompatible conditions are deliberately not inferred.
COMPARE = re.compile(
    r"([A-Za-z][\w.-]*)\s+(?:has|had|achieved|achieves|reported|reports)\s+(higher|lower)\s+([A-Za-z][\w-]*)\s+than\s+([A-Za-z][\w.-]*)[.!。]?",
    re.I,
)


def judge(row, report):
    d = row.get("definition")
    if not d:
        if row.get("method_group"):
            return "group_only", "逐项查看组内方法，不能据此宣称某个方法单独胜出。"
        if row["status"] == "unresolved":
            return "missing_source", "未找到对应数字，核对单位、实验版本和原始结果。"
        return "needs_interpretation", "核对分母和条件，数值检索无法单独支持主张。"
    _, unit = parse_token(row["raw"], "")
    original = Decimal(d["source_value"])
    schema = report["sources"][d["source"]].get("schema", {})
    declared = schema.get("units", {}).get(d["pointer"].split("/")[-1], "")
    possible = list(scaled(original, row["unit"], words(d["pointer"]), declared))
    if (
        not declared
        and row["unit"] == "percent"
        and 0 < abs(original) <= 1
        and row.get("links")
        and row["links"][0]["scale"] == 1
    ):
        return "needs_interpretation", "来源未说明小数表示比例还是百分数，需核对倍率。"
    if any(t in row.get("cell_text", "") for t in ("±", "/", "（", "(")):
        return "needs_interpretation", "复合单元格须分别核对计数、估计与区间。"
    if row.get("excluded") or row.get("conflicting_declarations"):
        return "needs_interpretation", "来源有条件或版本冲突。"
    if row["unit"] in ("percent", "pp") and declared.lower() in {
        "count",
        "samples",
        "ms",
        "seconds",
        "bytes",
    }:
        return "needs_interpretation", "字段单位和稿件单位不一致，不能直接对照。"
    if d["basis"] == "declared_pair" or report["issues"]:
        return "needs_interpretation", "检查推断的简称或扫描缺口后再判断。"
    if (
        row["status"] == "candidate"
        and row["links"][0]["source"] == d["source"]
        and row["links"][0]["pointer"] == d["pointer"]
    ):
        return (
            "consistent_value",
            "表中数值与选定记录按显示精度一致。仍需核对实验有效性。",
        )
    if (
        not row["links"]
        and possible
        and not re.search(r"[/±(（]", row.get("cell_text", ""))
        and (unit == "number" or row["unit"] == unit)
    ):
        return (
            "value_conflict",
            "按行名和列名查得的字段与显示值冲突，核查版本、单位和舍入。",
        )
    return "needs_interpretation", "检查该单元格中每个数字的含义。"


def comparisons(lines, table):
    for n, line in enumerate(lines, 1):
        m = COMPARE.fullmatch(line.strip())
        if m:
            a, direction, metric, b = m.groups()
        elif zh := re.fullmatch(
            r"([A-Za-z][\w.-]*?)的([\u4e00-\u9fffA-Za-z0-9]+?)(高于|低于)([A-Za-z][\w.-]*)[。]?",
            line.strip(),
            re.ASCII,
        ):
            a, metric, verb, b = zh.groups()
            direction = "higher" if verb == "高于" else "lower"
        elif win := re.fullmatch(
            r"([A-Za-z][\w.-]*)\s+outperform(?:ed|s)\s+([A-Za-z][\w.-]*)\s+on\s+(accuracy|recall|precision|f1|latency|error|loss)\.?",
            line.strip(),
            re.I,
        ):
            a, b, metric = win.groups()
            direction = "lower" if metric.lower() in {"latency", "loss", "error"} else "higher"
        else:
            continue
        matched = []
        for model in (a, b):
            cells = [
                r
                for r in table
                if key(r["row"]) == key(model)
                and column_names(r["header"]) & column_names(metric)
                and r["verdict"] == "consistent_value"
            ]
            if len(cells) != 1:
                break
            matched.append(cells[0])
        verdict = "needs_interpretation"
        if len(matched) == 2:
            left, right = matched
            fields = [r["definition"] for r in matched]

            def scope(r, who):
                d = r["definition"]
                path = tuple("*" if key(t) == key(who) else t for t in d["pointer"].split("/"))
                return r["table"], r["unit"], d["source"], path

            if (
                scope(left, a) == scope(right, b)
                and left["links"][0]["scale"] == right["links"][0]["scale"]
                and key(a) != key(b)
            ):
                x, y = [Decimal(d["source_value"]) for d in fields]
                ok = x > y if direction.lower() == "higher" else x < y
                verdict = "supported_direction" if ok else "contradicted_direction"
        yield dict(
            line=n,
            claim=line.strip(),
            verdict=verdict,
            evidence=[r["definition"] for r in matched],
            scope="仅核对同表同来源的数值方向，不判断显著性、机制或公平性。",
        )


def assess(root, report, venue=None, article_type=None, library=None):
    if not report.get("manuscripts"):
        return dict(status="select_manuscript", papers=report.get("papers", []))
    slug = (venue or "").strip().casefold()
    policy = VENUES.get(slug)
    editor = dict(
        venue=venue,
        guide=policy[0] if policy else None,
        focus=policy[1] if policy else "从原稿和项目记录找目标刊，核实范围、文种和当前作者指南。",
        policy_verified=False,
        pending=[
            "目标刊最新规则与范围",
            "引文原文与更正撤稿",
            "作者同意、伦理、数据许可和 AI 使用声明",
            "最终渲染与投稿附件",
        ],
    )
    paired = paired_scores(root, report["sources"])
    docs = {}
    for name, doc in report["manuscripts"].items():
        raw = read(local(root, name))
        if digest(raw) != doc["sha256"]:
            raise ValueError("manuscript changed while reviewing")
        lines = raw.decode("utf-8-sig").splitlines()
        examples = compare_examples(lines, venue, article_type, library)
        discrepancies = cross_section(lines)
        format_check = front_matter(lines, venue)
        if format_check:
            editor.update({k: format_check[k] for k in ("guide", "focus", "scope")})
        sections = {}
        for n, txt in enumerate(lines, 1):
            title = re.match(
                r"^(?:#+\s+|\\(?:sub)*section\*?\{|\\begin\{abstract\}|\*\*Abstract\*\*)(.*)",
                txt.strip(),
                re.I,
            )
            if not title:
                continue
            for label, pattern in (
                ("研究问题", "abstract|introduction|摘要|引言"),
                ("研究设计", "experiment|method|setup|实验|方法"),
                ("结果", "results|evaluation|finding|结果|评估"),
                ("边界", "limitation|discussion|局限|讨论"),
            ):
                if re.search(pattern, txt, re.I):
                    sections.setdefault(label, []).append(n)
        holds = []
        prompts = []
        rows = []
        for i, line in enumerate(lines, 1):
            if HOLD.search(line) or PLACEHOLDER.search(line):
                holds.append(
                    dict(
                        line=i,
                        text=line[:220],
                        action="检查暂停声明或待补项，确认解除条件。",
                    )
                )
            for pattern, action in RISKS:
                hit = re.search(pattern, line, re.I)
                if hit:
                    prompts.append(dict(line=i, trigger=hit[0], action=action))
        for r in doc["links"]:
            verdict, reason = judge(r, report)
            rows.append(dict(r, verdict=verdict, reason=reason))
        checks = relevant_checks(rows, report)
        pending = any(c["status"] != "agrees" for c in checks)
        provenance = []
        for source in sorted({r["links"][0]["source"] for r in rows if r["status"] == "candidate"}):
            for parent in report["sources"][source].get("lineage", {}).get("parents", []):
                if parent["status"] != "unique":
                    provenance.append(dict(source=source, **parent))
        if pending or provenance:
            for r in rows:
                if r["verdict"] == "consistent_value" and r.get("links"):
                    src = r["links"][0]["source"]
                    if any(p["source"] == src for p in provenance) or any(
                        c["status"] != "agrees" for c in relevant_checks([r], report)
                    ):
                        r.update(
                            verdict="needs_interpretation",
                            reason="字段值相符，仍需核对上游来源或聚合。",
                        )
        claims = list(comparisons(lines, [x for x in rows if "table" in x]))
        statements, coverage = inventory(lines, rows, claims)
        semantic = semantic_checks(statements)
        traced = trace(statements, rows, report)
        checked = {c["line"] for c in claims}
        prompts = [q for q in prompts if q["line"] not in checked]
        for i, line in enumerate(lines, 1):
            if i not in checked and re.search(
                r"higher|lower|better|worse|beats?\b|高于|低于|好于|超过", line, re.I
            ):
                prompts.append(
                    dict(
                        line=i,
                        trigger="未自动判定比较关系",
                        action="逐项核查比较对象、否定、条件与方向。",
                    )
                )
        active = {r["links"][0]["source"] for r in rows if r["status"] == "candidate"}
        gates = []
        for source in sorted(active):
            schema = report["sources"][source].get("schema", {})
            stopped = [
                k for k in ("paper_go", "advance", "decision.advance") if schema.get(k) is False
            ]
            failed = [k for k, v in schema.get("gates", {}).items() if not v]
            failed += [
                "gates." + k
                for k, v in report["sources"][source].get("lineage", {}).get("gates", {}).items()
                if not v
            ]
            if stopped or failed:
                gates.append(dict(source=source, stopped=stopped, failed=failed))
        argument = audit(lines, statements, rows, gates)
        conflicts = sum(
            x["verdict"] in {"value_conflict", "contradicted_direction"} for x in rows + claims
        )
        status = (
            "hold"
            if holds
            or conflicts
            or any(c["status"] == "disagrees" and c["basis"] == "declared" for c in checks)
            or any("paper_go" in g["stopped"] for g in gates)
            else (
                "review_required"
                if (
                    not rows
                    or paired
                    or semantic
                    or discrepancies
                    or examples
                    or format_check
                    or pending
                    or provenance
                    or any(x["verdict"] != "supported_direction" for x in statements)
                    or prompts
                    or gates
                    or report["issues"]
                    or any(
                        x["verdict"] not in ("consistent_value", "supported_direction")
                        for x in rows + claims
                    )
                )
                else "local_checks_clear"
            )
        )
        docs[name] = dict(
            status=status,
            sha256=doc["sha256"],
            holds=holds,
            gates=gates,
            section_hints=sections,
            cross_section=discrepancies,
            semantic_checks=semantic,
            argument_audit=argument,
            trace_summary=traced,
            journal_examples=examples,
            venue_checks=format_check,
            review_questions=prompts,
            counts=dict(Counter(r["verdict"] for r in rows + claims)),
            claims=claims,
            statements=statements,
            coverage=coverage,
            checks=checks,
            provenance_gaps=provenance,
            values=rows,
        )
    return dict(
        status=max(
            (v["status"] for v in docs.values()),
            key=["local_checks_clear", "review_required", "hold"].index,
        ),
        editor=editor,
        documents=docs,
        paired_scores=paired,
        issues=report["issues"],
        roots=report["roots"],
        sources=report["sources"],
        arithmetic=report.get("arithmetic", {}),
        scope="作者自查。仅核对可追溯数字及受限比较。未完成审稿、引用核验或正式投稿。",
    )


def show(result):
    if result["status"] == "select_manuscript":
        return "请指定稿件版本\n" + "\n".join(result["papers"])
    label = {
        "hold": "建议暂缓，先解决明确冲突或暂停条件",
        "review_required": "证据仍需复核，建议先补齐再投稿",
        "local_checks_clear": "本地数值检查通过，可进入编辑与投稿材料核验",
    }
    out = [
        "# 论文初审",
        label[result["status"]],
        result["scope"],
        "## 编辑初筛",
        result["editor"]["focus"],
        "待核对项目包括" + "、".join(result["editor"]["pending"]),
    ]
    if result["editor"]["guide"]:
        out.append(result["editor"]["guide"])
    if result.get("paired_scores"):
        out.append(
            "逐任务配对复算，按文件名排序。需核对方法、版本与统计对象 "
            + json.dumps(result["paired_scores"], ensure_ascii=False)
        )
    for name, doc in result["documents"].items():
        out.extend(["## " + name, label[doc["status"]]])
        examples = doc.get("journal_examples")
        if examples:
            out.append(f"同刊参考 {examples['status']} · {examples['scope']}")
            for ref in examples["examples"]:
                out.append(
                    f"- {ref['url']} {ref['locator']} · {ref['basis']} {ref['boundary']} {ref['action']} 稿内定位 {ref['manuscript_lines']} 待找 {ref['missing_cues']}"
                )
        profile = doc.get("venue_checks")
        if profile:
            out.append(
                f"范围 {profile['scope']} · 离线参考 {profile['checked']}，须复核当期指南和文种。"
            )
            for key, title in (
                ("abstract_words", "摘要估计词数"),
                ("keywords", "关键词数"),
            ):
                item = profile[key]
                out.append(
                    f"- {title} {item['value']} · 参考范围 {item['bounds']} · {item['status']}"
                )
        for pair in doc.get("cross_section", []):
            out.append(
                f"- 跨节核查 {pair['unit']} L{pair['line']} {pair['value']} / "
                f"L{pair['other_line']} {pair['other_value']}。核对统计范围和版本，差异未判错。"
            )
        argument = doc["argument_audit"]
        out.append("科学论证回查 · " + argument["scope"])
        for link in [item for item in argument["chains"] if item["questions"]][:8]:
            for q in link["questions"]:
                locations = ", ".join("L" + str(x["line"]) for x in q.get("locations", []))
                out.append(f"- L{link['line']} {q['action']} {locations}")
        for pair in doc["semantic_checks"]:
            out.append(
                f"- 语义待核 L{pair['line']} / L{pair['other_line']} · {pair['question']} · 共同词 {', '.join(pair['shared'])}"
            )
        out.append(
            "主张定位汇总（仅为候选，需确认含义） "
            + json.dumps(doc["trace_summary"], ensure_ascii=False)
        )
        for statement in doc["statements"]:
            trace_info = statement["trace"]
            for ref in trace_info["weak_leads"]:
                out.append(
                    f"- L{statement['line']} 低置信线索 {ref['source']}#{ref['pointer']} · {ref['reason']}，不计为主张证据"
                )
            for ref in trace_info["table_context"]:
                out.append(
                    f"- L{statement['line']} → 表 L{ref['line']} {ref['method']} {ref['metric']} → {ref['source']}#{ref['pointer']} · 仅定位"
                )
            if trace_info["measurements"]:
                refs = ", ".join(
                    f"{x['raw']} → {x['source']}#{x['pointer']} ({x['strength']})"
                    for x in trace_info["measurements"]
                )
                out.append(
                    f"- L{statement['line']} {trace_info['status']} · {statement['sentence'][:95]} · {refs}"
                )
        if doc["section_hints"]:
            out.append(
                "可从这些标题开始检查（只定位，尚未评价内容） "
                + "、".join(f"{k} L{v[0]}" for k, v in doc["section_hints"].items())
            )
        for r in doc["holds"] + doc["review_questions"]:
            out.append(f"- 第 {r['line']} 行 · {r.get('trigger', r.get('text'))} · {r['action']}")
        for g in doc["gates"]:
            out.append(
                f"- {g['source']} 存在未通过的实验条件 {g['stopped'] + g['failed']}，核对它限制的是哪条主张。负结果仍可如实报告。"
            )
        out.append("### 关键句和复算")
        out.append(
            f"提取 {len(doc['statements'])} 句，仅作为复核入口。关联复算 {len(doc['checks'])} 项，待核上游记录 {len(doc['provenance_gaps'])} 项。"
        )
        for c in doc["checks"]:
            if c["status"] != "agrees":
                out.append(
                    f"- {c['source']}#{c['target']} · {c['basis']} · {c['op']} · 记录 {c['stored']}，复算 {c.get('calculated', c.get('reason'))}。先确认公式与单位。"
                )
        priority = {
            "contradicted_direction": 0,
            "value_conflict": 0,
            "evidence_gap": 1,
            "unresolved_scope": 2,
            "design_review": 3,
        }
        for item in sorted(
            doc["statements"],
            key=lambda x: (priority.get(x["verdict"], 4), not x["tags"]),
        )[:5]:
            out.append(f"- 第 {item['line']} 行 · {item['sentence'][:130]} · {item['actions'][0]}")
        out.append("### 审稿人视角的证据核对")
        for r in doc["claims"] + doc["values"]:
            d = r.get("definition") or next(iter(r.get("links", [])), {})
            if r.get("status") == "ambiguous":
                d = {}
            source = f" · {d['source']}#{d['pointer']} 原值 {d['source_value']}" if d else ""
            verdict = {
                "consistent_value": "数值一致",
                "value_conflict": "数值冲突",
                "group_only": "方法组",
                "missing_source": "未定位",
                "needs_interpretation": "待核",
                "supported_direction": "方向吻合",
                "contradicted_direction": "方向相反",
            }[r["verdict"]]
            if r.get("evidence"):
                source = " · " + " 对比 ".join(
                    f"{v['source']}#{v['pointer']} 原值 {v['source_value']}" for v in r["evidence"]
                )
            out.append(
                f"- 第 {r['line']} 行 · {r.get('raw', r.get('claim'))} · {verdict}{source} · {r.get('reason', r.get('scope'))}"
            )
    if result["issues"]:
        out.extend(["## 扫描范围和缺口", *result["issues"]])
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path.cwd())
    p.add_argument("--paper", action="append")
    p.add_argument("--also-root", type=Path, action="append", default=[])
    p.add_argument("--venue")
    p.add_argument("--article-type", help="Filter the local comparison set by article type")
    p.add_argument(
        "--examples",
        type=Path,
        help="Explicit local reading notes JSON, replaces bundled examples",
    )
    p.add_argument("--json", action="store_true")
    args = p.parse_args()
    if (args.examples or args.article_type) and not args.venue:
        p.error("use --venue with --examples or --article-type")
    try:
        result = assess(
            args.root,
            scan(args.root, args.paper, args.also_root),
            args.venue,
            args.article_type,
            args.examples,
        )
        print(
            json.dumps(result, ensure_ascii=False, default=str, indent=2)
            if args.json
            else show(result)
        )
        return 1 if result["status"] == "select_manuscript" else 0
    except (OSError, ValueError, TypeError, ArithmeticError, RecursionError) as exc:
        print(f"Review stopped: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
