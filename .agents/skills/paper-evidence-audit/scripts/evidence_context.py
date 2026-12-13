"""Distinguish statistical scope, document identity and repeated evidence."""

from __future__ import annotations
from collections import defaultdict
from functools import lru_cache
import os
from pathlib import Path
import re

from extract_audit_items import NUMBER_RE
from relations import sentences


# Each axis contains mutually exclusive readings. Only explicit conflicts veto.
AXES = (
    {"probe": r"\bprobe\b", "tune": r"\btune\b", "fit": r"\bfit set\b"},
    {
        "conditional": r"\b(?:cond|conditional|conditioned)\b|条件成功率",
        "common": r"\b(?:common|shared)(?:\d+|\s+(?:cohort|subset|panel|tasks))?\b|共同子集|共同任务",
        "fixed": r"\b(?:joint delivery|fixed denominator|all scheduled|delivery fixed target)\b|固定分母",
    },
    {"micro": r"\bmicro\b", "macro": r"\bmacro\b"},
    {"mean": r"\b(?:mean|average)\b|平均", "median": r"\bmedian\b|中位数"},
    {
        "upper": r"\b(?:hi|upper bound|ci upper|ci high)\b|上界",
        "lower": r"\b(?:lo|lower bound|ci lower|ci low)\b|下界",
    },
    {"precision": r"\bprecision\b|精确率", "recall": r"\brecall\b|召回率", "f1": r"\bf1\b"},
    {
        "test": r"\b(?:test|held out|heldout)\b|测试集",
        "dev": r"\b(?:dev|development|validation)\b|验证集|开发集",
        "train": r"\btrain(?:ing)?\b|训练集",
    },
)
PATTERNS = [{k: re.compile(v, re.I) for k, v in axis.items()} for axis in AXES]
ALIASES = {
    "gains": "up",
    "losses": "down",
    "delivered": "delivery",
    "delivers": "delivery",
    "conditional": "cond",
    "conditioned": "cond",
    "diff": "difference",
    "projected": "projection",
    "tasks": "task",
    "questions": "question",
    "variants": "variant",
    "hits": "hit",
    "users": "user",
    "samples": "sample",
    "cases": "case",
    "changed": "change",
    "changes": "change",
    "trials": "trial",
    "clusters": "cluster",
    "families": "family",
    "lower": "lo",
    "upper": "hi",
}


@lru_cache(maxsize=8192)
def facets(text):
    text = re.sub(r"[_:/-]+", " ", text.replace("~1", "/"))
    result = {}
    for idx, axis in enumerate(PATTERNS):
        found = [k for k, pattern in axis.items() if pattern.search(text)]
        if len(found) == 1:
            result[idx] = found[0]
    return result


@lru_cache(maxsize=8192)
def tags(text):
    return {ALIASES.get(k, k) for k in re.findall(r"[a-z]+", text.lower()) if len(k) > 1}


def explicit_denominator(text):
    matches = set(re.findall(r"(?:\bn\s*=\s*|\bout of\s+|\bof\s+|/)\s*(\d[\d,]*)", text, re.I))
    return next(iter(matches)).rstrip(",").replace(",", "") if len(matches) == 1 else None


def prior_sentences(text):
    result = {}
    last = ""
    for line_no, line in enumerate(text.splitlines(), 1):
        if not line.strip() or "|" in line or "&" in line or line.lstrip().startswith(("#", "\\")):
            last = ""
            continue
        for start, part in sentences(line):
            if part.strip():
                result[line_no, start] = last
                last = part.strip()[-500:]
    return result


# Pair only adjacent entities in an explicit ordered expression. No model inference.
PAIR = re.compile(
    r"(?<![A-Za-z0-9])([A-Za-z][A-Za-z0-9_-]*)\s*(?:和|与|、|\band\b)\s*([A-Za-z][A-Za-z0-9_-]*)(?![A-Za-z0-9])",
    re.I,
)
ORDER = re.compile(r"分别|依次|\brespectively\b", re.I)


def binding(sentence, offset, previous):
    former = re.match(r"\s*(?:the\s+)?(former\b|latter\b|前者|后者)", sentence, re.I)
    if former:
        pairs = list(PAIR.finditer(previous))
        if len(pairs) == 1:
            position = 1 if former[1].lower() in ("former", "前者") else 2
            return pairs[0][position], "antecedent"
    order = ORDER.search(sentence)
    if not order or (order[0] in ("分别", "依次") and offset < order.start()):
        return None, None
    nums = list(NUMBER_RE.finditer(sentence))
    prefix = sentence[: nums[0].start()] if nums else sentence
    if not PAIR.search(prefix) and (len(nums) == 2 or not re.search(r"[,、]", prefix)):
        prefix = previous
    if len(nums) >= 3:
        names = re.search(
            r"([A-Za-z][\w-]*(?:\s*(?:,|、|和|与|\band\b)\s*(?:and\s+)?[A-Za-z][\w-]*){2,})\s*(?:分别|依次|scored|achieved|obtained|had|were|are|$)",
            prefix,
            re.ASCII | re.I,
        )
        if names:
            entities = re.split(
                r"\s*(?:,|、|和|与|\band\b)\s*(?:and\s+)?", names[1], flags=re.I | re.ASCII
            )
            if len(entities) == len(nums) == len(set(entities)) and all(
                re.search(r"[,，、和与]|\band\b", sentence[a.end() : b.start()], re.I)
                for a, b in zip(nums, nums[1:])
            ):
                for entity, m in zip(entities, nums):
                    if m.start() == offset:
                        return entity, "ordered"
        return None, "unordered"
    pairs = list(PAIR.finditer(prefix))
    if len(pairs) != 1 or len(nums) != 2:
        return None, "unordered"
    if re.search(r"(?:,|、|和|与|\band\b)\s*$", prefix[: pairs[0].start()], re.I):
        return None, "unordered"
    if re.match(r"\s*(?:、|和|与|\band\b|,\s*[A-Z])", prefix[pairs[0].end() :]):
        return None, "unordered"
    if not re.search(r"[,、和与]|\band\b", sentence[nums[0].end() : nums[1].start()], re.I):
        return None, "unordered"
    for i, m in enumerate(nums, 1):
        if m.start() == offset:
            return pairs[0][i], "ordered"
    return None, "unordered"


def versions(origin, meta):
    path = Path(origin.split(":", 1)[1])
    parts = path.parent.parts
    declared = meta.get("declared", {})
    ids = {k: str(v) for k, v in declared.items() if k != "synthetic" and isinstance(v, str)}
    for k in ("run_id", "experiment_id", "plan_sha256"):
        if k in meta:
            ids[k] = str(meta[k])
    for i, key in enumerate(parts[:-1]):
        if key.lower() in ("runs", "experiments"):
            ids.setdefault("run_path" if key.lower() == "runs" else "experiment_path", parts[i + 1])
    for part in path.parts:
        m = re.search(r"(?:^|[-_.])(v\d+(?:\.\d+)*)(?:$|[-_.])", part, re.I)
        if m:
            ids.setdefault("path_version", m[1])
    return ids


def mentions_version(context, identity):
    return [
        v
        for k, v in identity.items()
        if (len(v) >= 4 or re.fullmatch(r"v\d+", v, re.I))
        and re.search(r"(?<![\w-])" + re.escape(v) + r"(?![\w-])", context, re.I)
    ]


def group_links(ranked, sources):
    """Group only exact file copies with the same origin identity and pointer,
    or exact repetitions of an identified row in one artifact."""
    grouped = defaultdict(list)
    for score, link in ranked:
        origin = link["source"]
        meta = sources[origin]
        identity = tuple(sorted(meta["identity"].items()))
        # Equal bytes in anonymous files do not establish a common experiment.
        scope = (
            origin.split(":", 1)[0]
            if any(k in dict(identity) for k in ("run_id", "run_path"))
            else origin
        )
        ptr = link["pointer"]
        parent, _, leaf = ptr.rpartition("/")
        record = meta.get("repeat_rows", {}).get(parent)
        key = (scope, identity, meta["sha256"], (record, leaf) if record else ptr, link["scale"])
        grouped[key].append((score, link))
    output = []
    for matches in grouped.values():
        score, best = max(matches, key=lambda x: x[0])
        if len(matches) > 1:
            best["equivalent"] = [
                dict(source=link["source"], pointer=link["pointer"])
                for _, link in matches
                if link is not best
            ]
        output.append((score, best))
    return output


def rate_role(cell, unit, raw):
    """A rate cell can contain three different observations, e.g. 3/15 (20%)."""
    fraction = re.search(r"(?<![\d./])(\d+)\s*[/／]\s*(\d+)(?![\d./])", cell)
    if not fraction:
        return None, None
    if unit == "percent":
        return fraction[2], "rate"
    if fraction[1] != fraction[2]:
        if raw == fraction[1]:
            return fraction[2], "numerator"
        if raw == fraction[2]:
            return fraction[2], "denominator"
    return None, None


def role_match(role, leaf):
    if role == "numerator":
        return leaf in {"successes", "count", "numerator", "hits", "positive", "accepted"}
    if role == "denominator":
        return leaf in {"n", "total", "denominator", "sample_size"}
    if role == "rate":
        return leaf in {"estimate", "rate", "proportion", "fraction", "percent", "pct"}
    return False


def primary_mapping(ptr, meta):
    """Only a declared primary mapping can resolve a transform tie."""
    components = ptr.replace("~1", "/").split("/")
    mapping = meta.get("declared", {}).get("primary_activation_mapping", {})
    return any(mapping.get(k) == v for k, v in zip(components, components[1:]))


def selected_sources(text, path):
    """Only an explicit affirmative selection makes a document-wide run preference."""
    selected = set()
    for line in text.splitlines():
        for m in re.finditer(r"\[([^\]]{1,120})\]\(([^)]{1,350})\)", line):
            pre = re.split(r"[。；;.!?]", line[: m.start()])[-1][-55:]
            if re.search(
                r"保留|废弃|不用|未采用|历史|旧版|\b(?:not|old|previous|retired|discarded)\b",
                pre,
                re.I,
            ):
                continue
            if re.search(
                r"正式使用|正式采用|主结果使用|主实验采用|采用修正后|"
                r"\b(?:we use|primary results? (?:use|from)|selected run|accepted results?)\b",
                pre,
                re.I,
            ):
                selected.add("p1:" + os.path.normpath(Path(path).parent / m[2]))
    return selected


def subject_hint(context, raw, column):
    """A unit or entity immediately adjoining a count is stronger than one elsewhere."""
    left = context[:column]
    right = context[column + len(raw) :]
    near = re.match(
        r"\s*(?:条|个|份|次|项|名|种|道|组)?\s*([A-Za-z][A-Za-z0-9_-]+|任务|问题|用户|变体|样本|论文|预测|记录)",
        right,
    )
    if near:
        word = near[1].lower()
        mapped = {
            "任务": "tasks",
            "问题": "questions",
            "用户": "users",
            "变体": "variants",
            "样本": "samples",
            "论文": "papers",
            "预测": "predictions",
            "记录": "records",
        }
        return mapped.get(word, word)
    before = re.search(r"([a-zA-Z][\w.-]{1,45}?)\s*(?:有|为|为数|共|是|=)$", left, re.ASCII)
    return before[1].lower() if before else ""


def threshold_families(ranked, sources):
    groups = defaultdict(list)
    for _, link in ranked:
        origin = link["source"]
        parent, _, field = link["pointer"].rpartition("/")
        row = sources[origin].get("threshold_rows", {}).get(parent)
        if row and field != "threshold":
            group, threshold = row
            groups[origin, field, group, link["source_value"]].append(
                dict(threshold=threshold, pointer=link["pointer"])
            )
    return [
        dict(source=source, field=field, source_value=value, locations=items)
        for (source, field, _, value), items in groups.items()
        if len({r["threshold"] for r in items}) > 1
    ]
