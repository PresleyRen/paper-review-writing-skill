"""Map table dimensions independently of the reported number. No project code runs."""

from __future__ import annotations
from collections import defaultdict
from functools import lru_cache
from pathlib import PurePosixPath
import re


@lru_cache(maxsize=8192)
def key(text):
    return re.sub(r"[\W_]+", "", text.casefold())


def declarations(data):
    """Only small, literal, non-executable metadata. Never read a path from a result."""
    out = {}
    if not isinstance(data, dict):
        return out

    def label(x):
        return isinstance(x, str) and bool(re.fullmatch(r"[\w .+()%-]{1,80}", x))

    for k in (
        "primary_rule",
        "primary_metric",
        "primary_config",
        "primary_method",
        "primary_endpoint",
        "primary_model",
        "primary_pair",
        "primary_methods",
    ):
        v = data.get(k)
        if label(v):
            out[k] = [v]
        elif isinstance(v, list) and 0 < len(v) <= 32 and all(map(label, v)):
            out[k] = v
    for k in (
        "method_aliases",
        "model_aliases",
        "units",
        "metric_aliases",
        "field_aliases",
        "metric_definitions",
        "column_map",
    ):
        m = data.get(k)
        if isinstance(m, dict) and len(m) <= 128:
            pairs = {a: v for a, v in m.items() if label(a) and label(v)}
            if pairs:
                out[k] = pairs
    for k in ("paper_go", "advance"):
        if type(data.get(k)) is bool:
            out[k] = data[k]
    decision = data.get("decision")
    if isinstance(decision, dict):
        if type(decision.get("advance")) is bool:
            out["decision.advance"] = decision["advance"]
        gates = decision.get("gates")
        if isinstance(gates, dict) and len(gates) <= 64:
            out["gates"] = {k: v for k, v in gates.items() if label(k) and type(v) is bool}
    return out


def merge_protocol(meta, protocol):
    # A disagreement is not resolved by preferring either source.
    for name, val in protocol.items():
        if name in ("paper_go", "advance", "decision.advance", "gates"):
            continue
        if name in meta and meta[name] != val:
            meta.setdefault("conflicts", []).append(name)
            del meta[name]
        else:
            meta[name] = val


def column_names(header):
    clean = re.sub(r"\\(?:textbf|mathrm|textit)|[{}*$]", "", header).strip()
    base = re.split(r"\s*[\[(（%↑↓]", clean)[0].strip()
    names = {key(clean), key(base)} - {""}
    short = re.match(r"^([A-Za-z][A-Za-z0-9_]*)(?=[\u4e00-\u9fff]|\s*[:：])", base)
    if short:
        names.add(key(short[1]))
    for alias in re.findall(r"[(（]([A-Za-z][A-Za-z0-9_-]{0,14})[）)]", clean):
        names.add(key(alias))
    aliases = {
        "准确率": "accuracy",
        "精确率": "precision",
        "召回率": "recall",
        "通过率": "passrate",
        "样本量": "n",
        "总数": "total",
        "延迟": "latency",
        "平均延迟": "meanlatency",
        "acc": "accuracy",
        "数量": "count",
        "误报": "fp",
        "漏报": "fn",
        "f1score": "f1",
        "标准差": "std",
    }
    if "平均" in header and "损失" in header and "oracle" in header.lower():
        names.add("meanregret")
    if re.search(r"完成动作|actions completed", header, re.I):
        names.add("completedactions")
    if re.search(r"计划动作|actions planned", header, re.I):
        names.add("plannedactions")
    if re.search(r"效用差|utility (?:change|difference)", header, re.I):
        names.update(("reward", "utility"))
    if re.search("USD", header, re.I):
        names.add("costusd")
    if re.search(r"得分|全局分|维度分|分差", header):
        names.add("score")
    return names | {aliases[n] for n in names if n in aliases}


def methods(text):
    """Return one set per named method. Short names alone are never evidence of a group."""
    text = re.sub(r"[*$]|（候选）", "", text).strip()
    if "/" in text and re.search(r"[0-9_-]", text):
        return [{key(text)}]
    parts = re.split(r"\s*(?:/|、|或|与|\band\b|\bor\b)\s*", text, flags=re.I)
    if not 1 <= len(parts) <= 10 or any(not key(p) for p in parts):
        return []
    # Shared family names in compact bilingual tables, e.g. random mean/raw tail.
    family = ""
    output = []
    for part in parts:
        normalized = key(part)
        tokens = []
        for pattern, term in (
            (r"随机(?:留类)?|random", "random"),
            (r"语义覆盖|coverage", "coverage"),
            (r"困难类留出|hard", "hard"),
            (r"已知类|indistribution", "id"),
            (r"均值|mean", "mean"),
            (r"相对尾部|relativetail", "relativetail"),
            (r"原始尾部|rawtail", "rawtail"),
            (r"accuracy", "accuracy"),
            (r"nll", "loss"),
            (r"原式", "raw"),
            (r"guard", "guarded"),
        ):
            if re.search(pattern, normalized):
                tokens.append(term)
        if tokens and tokens[0] in ("random", "coverage", "hard", "id"):
            family = tokens.pop(0)
        elif m := re.match(r"([a-z]+)原式", normalized):
            family = m[1]
        labels = {normalized}
        if family and len(tokens) == 1:
            labels.add(family + tokens[0])
        output.append(labels)
    return output


def model_names(label, decl):
    names = set(label)
    for k in ("method_aliases", "model_aliases"):
        for a, b in decl.get(k, {}).items():
            if key(a) in label:
                names.add(key(b))
            if key(b) in label:
                names.add(key(a))
    return names


def pair_alias(name, pair):
    # Infer an abbreviated base / qualified pair only from a shared declared
    # model stem and a unique suffix. No matching by row order or value.
    if len(pair) != 2:
        return False
    base, extended = sorted(map(key, pair), key=len)
    stem = re.sub(r"\d+$", "", base)
    if len(stem) < 2 or not extended.startswith(base) or base == extended:
        return False
    return {stem + "base": base, stem + extended[len(base) :]: extended}.get(name)


class TableSchema:
    def __init__(self, tokens, records, sources):
        self.columns = {}
        self.entries = defaultdict(list)
        self.sources = sources
        self.names = {}
        self.cache = {}
        headers = {loc["header"] for loc, _, _, _ in tokens if "table" in loc and loc["cell"] > 1}
        headers.update(loc["metric_name"] for loc, _, _, _ in tokens if "metric_name" in loc)
        for h in headers:
            self.columns[h] = column_names(h)
        if not headers:
            return
        wanted = set().union(*self.columns.values())
        for s, m in sources.items():
            decl = m.get("schema", {})
            aliases = defaultdict(set)
            for name in ("metric_aliases", "field_aliases", "column_map", "metric_definitions"):
                for a, b in decl.get(name, {}).items():
                    aliases[key(a)].add(key(b))
                    aliases[key(b)].add(key(a))
            for metric in decl.get("primary_metric", []):
                aliases[key(metric)].update(("primarymetric", "主指标"))
            self.names[s] = aliases
        wanted_ids = set()
        for loc, _, _, _ in tokens:
            if "metric_name" in loc:
                wanted_ids.add(key(loc["subject"]))
            if "table" in loc:
                for label in methods(loc["row"]):
                    wanted_ids.update(label)
        for m in sources.values():
            d = m.get("schema", {})
            wanted_ids.update(key(n) for n in d.get("primary_pair", []))
            for name in ("method_aliases", "model_aliases"):
                for a, b in d.get(name, {}).items():
                    wanted_ids.update((key(a), key(b)))
        for s, ptr, labels, x in records:
            leaf = key(ptr.rpartition("/")[2])
            if not (leaf in wanted or self.names[s].get(leaf, set()) & wanted):
                continue
            if len(self.entries[leaf]) >= 4097:
                continue
            # Strings on the same CSV/JSON row, or identifiers in the JSON path.
            parent = ptr.rpartition("/")[0]
            ids = {key(t) for t in parent.split("/") if len(t) <= 80 and not t.isdigit()} - {""}
            dimensions = sources[s].get("dimensions", {})
            prefix = parent
            while prefix and dimensions:
                if prefix in dimensions:
                    ids.update(key(t) for t in dimensions[prefix])
                    break
                prefix = prefix.rpartition("/")[0]
            if not dimensions and parent.rpartition("/")[2].isdigit():
                # For CSV and row arrays avoid treating ancestor metadata
                # (e.g. the overall winning method) as a row identifier.
                row_labels = list(labels[:-1])
                ancestor = next(
                    (t for t in reversed(parent.split("/")) if t and not t.isdigit()), None
                )
                if ancestor and ancestor in row_labels:
                    row_labels = row_labels[row_labels.index(ancestor) + 1 :]
                ids.update(key(t) for t in row_labels if t)
            if not ids & wanted_ids:
                continue
            self.entries[leaf].append((s, ptr, ids, x))

    def lookup(self, loc):
        if "metric_name" in loc:
            return self._lookup(loc["metric_name"], loc["subject"], "", "")
        if loc.get("cell", 0) < 2:
            return []
        cache_key = (loc["header"], loc["row"], loc.get("caption", ""), loc["row_header"])
        if cache_key not in self.cache:
            self.cache[cache_key] = self._lookup(*cache_key)
        return self.cache[cache_key]

    def _lookup(self, header, row, caption, row_header):
        group = methods(row)
        if not group:
            return []
        names = self.columns[header]
        secondary = bool(
            re.search(
                r"secondary|sensitivity|ablation|备选|消融|敏感性|次要",
                caption + row_header + header,
                re.I,
            )
        )
        results = []
        for leaf, entries in self.entries.items():
            if len(entries) > 4096:
                continue
            for s, ptr, ids, x in entries:
                if leaf not in names and not self.names[s].get(leaf, set()) & names:
                    continue
                if re.search(r"全局|global", header, re.I) and "global" not in ptr.lower():
                    continue
                if re.search(r"维度|dimension", header, re.I) and "dimension" not in ptr.lower():
                    continue
                if re.search(r"分差|效用差|difference", header, re.I) and not re.search(
                    r"minus|delta|diff|change", ptr, re.I
                ):
                    continue
                if re.search("分差|效用差|全局|维度", header):
                    if "per_" in ptr and not re.search(r"各|每个", header):
                        continue
                    if bool(re.search(r"分差|效用差", header)) != bool(
                        re.search(r"minus|delta|diff|change", ptr, re.I)
                    ):
                        continue
                decl = self.sources[s].get("schema", {})
                if decl.get("conflicts"):
                    continue
                # An explicitly named rule/config beats a documented default.
                override = re.search(
                    r"(?:\brule|\bconfig(?:uration)?|规则|配置)\s*[:=：]\s*([\w.-]+)",
                    caption + " " + header,
                    re.I,
                )
                if (
                    secondary
                    and not override
                    and any(t in decl for t in ("primary_config", "primary_rule"))
                ):
                    continue
                if override and key(override[1]) not in ids:
                    continue
                pair = decl.get("primary_pair", [])
                path = {key(z) for z in ptr.split("/")[:-1]}
                selected = [
                    k
                    for k, v in decl.items()
                    if k.startswith("primary_") and any(key(a) in ids for a in v)
                ]
                matches = []
                for i, label in enumerate(group):
                    inferred = pair_alias(next(iter(label)), pair) if len(label) == 1 else False
                    if model_names(label, decl) & ids:
                        matches.append((i, "label"))
                    elif inferred and inferred in path:
                        matches.append((i, "declared_pair"))
                if len(matches) != 1:
                    continue
                index, basis = matches[0]
                # Never substitute a primary rule for a named alternative.
                if not override and any(
                    k in decl and k not in selected for k in ("primary_rule", "primary_config")
                ):
                    continue
                rank = 0 if secondary else len(selected)
                results.append(
                    dict(
                        source=s,
                        pointer=ptr,
                        source_value=str(x),
                        field=leaf,
                        method=index,
                        basis=basis,
                        primary=selected,
                        rank=rank,
                    )
                )
        # A primary declaration breaks ties within its source only. Do not
        # infer an active experiment across different files from a shared label.
        best = defaultdict(int)
        for r in results:
            k = r["source"], r["method"]
            best[k] = max(best[k], r["rank"])
        best_rows = [r for r in results if r["rank"] == best[r["source"], r["method"]]]
        # An audit of the exact same pointer and value in the same run is
        # corroboration, not another method. Keep an explicit locator.
        original = {
            (PurePosixPath(r["source"]).parent, r["pointer"], r["source_value"]): r
            for r in best_rows
            if r["source"].endswith("/metrics.json") and "/runs/" in r["source"]
        }
        retained = []
        for r in best_rows:
            path = PurePosixPath(r["source"])
            origin = original.get((path.parent, r["pointer"], r["source_value"]))
            if origin and re.search(r"(?:^|[-_])audit[-_.]", path.name, re.I):
                origin.setdefault("corroborated_by", []).append(r["source"])
            else:
                retained.append(r)
        best_rows = retained
        if len(best_rows) != len(group) or {x["method"] for x in best_rows} != set(
            range(len(group))
        ):
            return []
        if len({r["source"] for r in best_rows}) != 1:
            return []
        return sorted(best_rows, key=lambda x: x["method"])
