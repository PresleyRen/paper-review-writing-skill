"""Local lexical comparison of sentence relationships. A change is a review lead."""
from __future__ import annotations

from collections import Counter
from functools import lru_cache
import re

from extract_audit_items import NUMBER_RE

BOUNDARY = re.compile(r"(?<!\d)\.(?=\s|$)|(?<=\d)\.(?!\d)|[!?。！？;；]|\n")
PRONOUN = re.compile(r"^(?:it\b|its\b|this (?:model|method|system|approach|configuration)\b|该方法|该模型|它)", re.I)
COMPARATOR = re.compile(r"\b(?:over|versus|vs\.?|against|than|compared (?:with|to)|relative to)\s+|相比于?|优于|低于|高于", re.I)
MODEL = re.compile(r"(?<![\w-])(?:[A-Z][a-z]*[A-Z0-9][A-Za-z0-9-]*|[A-Z][a-z]+[A-Z][a-z]+)(?![\w-])")
CUES = {
    "loss": r"\b(?:trailed|underperformed|lost to|fell behind)\b|落后",
    "negative": r"\b(?:no|never|not(?! only)|without|neither|cannot)\b|没有|未能|并非|不能",
    "higher": r"\b(?:higher|more|larger|raised?|increased?|rose|gained?|gains?)\b|高于|升高|增加",
    "lower": r"\b(?:lower|lowered|fewer|smaller|decreased?|fell|lost|losses)\b|低于|降低|下降",
    "win": r"\b(?:outperformed|beat|led|best|won|wins?|winners?)\b|优于|胜出",
    "tie": r"\b(?:tied|ties|matched)\b|持平",
    "post": r"\b(?:post[ -]?hoc|exploratory|retrospective|after scoring)\b|事后|探索性",
    "pre": r"\b(?:pre[ -]?(?:specified|registered|planned)|(?:before|prior to) scoring)\b|预先指定|预注册",
    "component": r"\b(?:ablation|isolated|component|feature alone)\b|消融|单独组件",
    "system": r"\b(?:complete|full|entire|end[- ]to[- ]end)\b|完整系统|端到端",
    "development": r"\b(?:development|training|tuning|used to develop)\b|开发集|训练集",
    "test": r"\b(?:test set|held[- ]out|independent testing)\b|测试集|留出集",
    "uncertain": r"\b(?:may|might|possibly|suggests?)\b|可能|或许",
    "same": r"\b(?:same|identical|unchanged)\b|相同|不变",
    "different": r"\b(?:different|changed|distinct)\b|不同|改变",
    "first": r"\b(?:first|earliest|initial)\b|首个|首次",
    "last": r"\b(?:last|latest|final)\b|最后一个",
    "retained": r"\b(?:retaining|retained|kept|keeping)\b|保留",
    "removed": r"\b(?:discarding|discarded|removed|removing|excluded)\b|移除|丢弃",
    "direct": r"\bdirectly\b|直接",
    "exclusive": r"\b(?:only|sole|alone)\b|只有|唯一",
    "success": r"\b(?:succeeded|successful|solved|passed)\b|成功",
    "failure": r"\b(?:failed|unsuccessful|unsolved)\b|失败",
    "observed": r"\b(?:observed|replayed|replay|actual|measured)\b|实测|观测",
    "predicted": r"\b(?:predicted|prediction|estimated|estimate)\b|预测|估计",
    "filtered": r"\bfiltered\b|筛选后",
    "unfiltered": r"\bunfiltered\b|未筛选",
    "upper": r"\b(?:at most|under|below|within)\b|至多|不超过",
    "lower_bound": r"\b(?:at least|above|exceeds?)\b|至少|(?<!不)超过",
    "pp": r"\b(?:percentage points?|pp)\b|个百分点",
}
PATTERNS = [(name, re.compile(p, re.I)) for name, p in CUES.items()]


@lru_cache(maxsize=4096)
def phrase(word):
    # ASCII identifiers should not match inside another model name.
    start = r"(?<![A-Za-z0-9_])" if word[0].isascii() and word[0].isalnum() else ""
    end = r"(?![A-Za-z0-9_])" if word[-1].isascii() and word[-1].isalnum() else ""
    return re.compile(start + re.escape(word) + end, re.I)


def spans(text, entities, auto=False):
    found = [(m.start(), m.end(), name) for name, values in entities.items()
             for word in values for m in phrase(word).finditer(text)]
    if auto:
        found += [(m.start(), m.end(), m.group()) for m in MODEL.finditer(text)
                  if not (re.fullmatch("[IVXLCDM]+", m.group())
                          and re.search(r"(?:Table|Fig|Section)\s+$", text[:m.start()], re.I))
                  and not any(a < m.end() and b > m.start() for a, b, _ in found)]
    return sorted(found)


def mentions(text, entities):
    return [name for _, _, name in spans(text, entities)]


def sentences(text):
    start = 0
    for m in BOUNDARY.finditer(text):
        yield start, text[start:m.start()]
        start = m.end()
    yield start, text[start:]


# Restricted local condition and endpoint phrases. Keep modifiers attached to the
# affected sentence rather than comparing document-wide bags of cue words.
CONDITION = re.compile(
    r"\b(?:graded|scored|grouped|weighted|stratified|split|normalized) by ([\w-]+)"
    r"|\b([\w]+)[ -]weighted\b|\b(?:equal|uniform) ([\w]+) weights?\b"
    r"|\b([\w]+)s? (?:received|had) equal weight\b"
    r"|\b(?:mean|median|average|missing|total) ([\w-]+)\b"
    r"|\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", re.I)


def following_owner(text, end, hits):
    """In 'x for A and y for B', each for-phrase binds to the preceding value."""
    for a, _, name in hits:
        if a >= end:
            if re.fullmatch(r"\s+(?:for|with)\s+", text[end:a], re.I):
                return name
            break
    return None


def frames(text, entities):
    """Keep multiplicity. Carry only one unambiguous antecedent sentence."""
    previous = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith(("#", "|", "\\section")):
            previous = []
        for pos, part in sentences(line):
            s = part.strip()
            if not s:
                continue
            hits = spans(s, entities, auto=True)
            named = [name for _, _, name in hits]
            prior = []
            if previous:
                if PRONOUN.match(s) and len(previous) == 1:
                    prior = previous[:1]
                elif len(previous) == 2:
                    if re.match(r"^(?:the former\b|前者)", s, re.I):
                        prior = previous[:1]
                    elif re.match(r"^(?:the latter\b|后者)", s, re.I):
                        prior = previous[-1:]
                elif len(previous) == 1 and re.search(r"\b(?:matched|beat|outperformed|trailed) it\b", s, re.I):
                    prior = previous[:1]
            ordered = []
            if re.search(r"分别|依次|\brespectively\b", s, re.I):
                candidates = named or previous
                if 2 <= len(candidates) <= 10 and len(set(candidates)) == len(candidates):
                    values = [m for m in NUMBER_RE.finditer(s)
                              if not any(a <= m.start() < b for a,b,_ in hits)]
                    if len(values) == len(candidates) and (not hits or hits[-1][1] <= values[0].start()):
                        ordered = candidates
            previous = list(dict.fromkeys(named)) if "|" not in line else []
            cues = [key for _, key in sorted((m.start(), key) for key, pat in PATTERNS
                                              for m in pat.finditer(s))]
            for match in CONDITION.finditer(s):
                term = next(g for g in match.groups() if g).casefold()
                cues.append("condition:" + (term[:-1] if term.endswith("s") and not term.endswith("ss") else term))
            comparisons = []
            for m in COMPARATOR.finditer(s):
                target = next((name for a, _, name in hits if a >= m.end() and a-m.end() <= 24), None)
                if target:
                    comparisons.append(target)
            counts = []
            for m in NUMBER_RE.finditer(s):
                if any(a <= m.start() < b for a, b, _ in hits):
                    continue
                # Keep comparison targets separate from the nearby method.
                owner = next((name for _, b, name in reversed(hits)
                              if b <= m.start() and name not in comparisons), None)
                # A count may keep its value but acquire a different statistical unit.
                unit = re.match(r"\s+(?:distinct |unique )?(tasks?|users?|probes?|histories|history|"
                                r"samples?|sessions?|questions?|windows?|requests?|records?|failures?|"
                                r"false alarms?|misses|cases?|trials?|tokens?|pages?|rounds?|hits?)\b",
                                s[m.end():], re.I)
                if ordered:
                    owner = ordered[len(counts)]
                owner = following_owner(s, m.end(), hits) or owner
                counts.append((m.group().replace(",", ""), owner or (prior or [None])[0],
                               unit.group(1).casefold() if unit else None))
            if counts or cues or comparisons or prior or len(named) >= 2:
                relation = (tuple(prior), tuple(named), tuple(comparisons), tuple(counts), tuple(cues))
                yield relation, dict(line=lineno, column=pos+len(part)-len(part.lstrip())+1,
                                     text=s, inherited=prior, entities=named, comparators=comparisons,
                                     numbers=counts, cues=cues)


def compare(before, after, entities):
    left = list(frames(before, entities))
    right = list(frames(after, entities))

    def unmatched(source, other):
        remaining = Counter(key for key, _ in other)
        out = []
        for key, row in source:
            if remaining[key]:
                remaining[key] -= 1
            else:
                out.append(row)
        return out

    return {"original": unmatched(left, right), "revision": unmatched(right, left)}
