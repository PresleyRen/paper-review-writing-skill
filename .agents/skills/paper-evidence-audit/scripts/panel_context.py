"""Table-local scales, endpoint roles and conservative selected-configuration ties."""

import re


METRIC = r"(?:macro|micro|weighted)?[-_ ]?(?:f[-_ ]?1|auroc|auc|accuracy|recall|precision|准确率|召回率|精确率)"
SCALE = r"(?:×|\\times|\*|乘(?:以)?)\s*100(?!\d|\.\d)"
SUMMARY = r"(?:mean|avg|average|overall|std|sd|平均(?:值)?|均值|总体|\d+[- ]?shots?)"


def panel_scale(title, header):
    """Only carry a named metric to compatible summary columns in that section."""
    metrics = re.findall(METRIC, title, re.I)
    if len(metrics) != 1 or not re.search(METRIC + r"\s*" + SCALE, title, re.I):
        return None
    if re.search(r"not |未乘|无需|不乘|instead|except|除外|原始", title, re.I):
        return None
    norm = lambda x: re.sub(r"[-_ ]", "", x.lower())
    if re.fullmatch(SUMMARY, header.strip(), re.I) or norm(header) == norm(metrics[0]):
        return norm(metrics[0])


def panel_rows(data):
    """Record complete sibling sets, including absent/ineligible array positions."""
    sizes = {}
    choices = {}
    flags = {}

    def walk(obj, path, depth):
        if depth > 10 or len(sizes) + len(choices) >= 10000:
            return
        if isinstance(obj, list):
            if len(obj) <= 512:
                sizes[path] = len(obj)
                for i, v in enumerate(obj):
                    walk(v, f"{path}/{i}", depth + 1)
        elif isinstance(obj, dict):
            if 2 <= len(obj) <= 128:
                for key, value in obj.items():
                    if not isinstance(value, dict) or len(value) < 2:
                        continue
                    m = re.fullmatch(
                        r"([\w.-]+?)[_-]selected(?:[_-](?:cal|dev|validation))?", key, re.I
                    )
                    if not m:
                        continue
                    peers = [
                        k
                        for k, v in obj.items()
                        if k != key
                        and "/" not in k
                        and "~" not in k
                        and k.lower().startswith((m[1].lower() + "-", m[1].lower() + "_"))
                        and "selected" not in k.lower()
                        and value == v
                    ]
                    if len(peers) == 1:
                        choices[path + "/" + key] = path + "/" + peers[0]
            for k, v in obj.items():
                if isinstance(v, bool) and len(flags) < 10000 and k.isidentifier():
                    flags[path + "/" + k] = int(v)
                if isinstance(v, (list, dict)):
                    walk(v, path + "/" + k.replace("~", "~0").replace("/", "~1"), depth + 1)

    walk(data, "", 0)
    return dict(sizes=sizes, choices=choices, flags=flags)


def resolve_panel(row, links, meta):
    """Resolve an existing tie only with independent evidence. Never collapse runs."""
    if len({(x["source"], x["scale"]) for x in links}) != 1:
        return
    if any(row.get(k) for k in ("definition", "method_group", "conflicting_declarations")):
        return
    header = row["header"]
    if row.get("panel_metric"):

        def norm(s):
            return re.sub("[-_ ]", "", s.lower())

        hits = [
            x
            for x in links
            if norm(x["pointer"].split("/")[-1]) == row["panel_metric"]
            and norm(row["row"]) in [norm(k) for k in x["pointer"].split("/")[:-1]]
        ]
        if len(hits) == 1 and re.fullmatch(
            r"mean|avg|average|overall|平均(?:值)?|均值|总体", header.strip(), re.I
        ):
            if (
                meta.get("endpoint_checks", {}).get(hits[0]["pointer"], {}).get("status")
                == "agrees"
            ):
                return hits[0], "named_aggregate"
    if len({x["source_value"] for x in links}) != 1:
        return
    # A selected result must have a matching producer assignment and identical
    # full sibling object. An explicitly named configuration still takes priority.
    if len(links) == 2:
        for x, other in (links, links[::-1]):
            ptr = x["pointer"]
            for end in (m.start() for m in re.finditer("/", ptr)):
                name = ptr[:end]
                original = meta.get("selection", {}).get(name)
                if not original or original["pointer"] + ptr[end:] != other["pointer"]:
                    continue
                family = re.split(r"[_-]selected", name.rsplit("/", 1)[-1], flags=re.I)[0]
                if not re.search(
                    r"(?<![\w-])" + re.escape(family) + r"(?![A-Za-z0-9_-])", header, re.I
                ):
                    continue
                if re.search(
                    r"\bk\s*=?\s*\d|ablation|all configurations|消融|所有配置", header, re.I
                ):
                    continue
                x["selection"] = original
                return x, "selected_configuration"
    # Multi-column encoding axes, e.g. ID mapping A vs ID mapping B.
    fields = links
    labels = re.findall(r"\bID\s*(?:mapping|映射)?\s*([a-z0-9]+)\b", row.get("axis_text", ""), re.I)
    if len(labels) == 1:
        pattern = r"(?:^|[-_/])id[-_]" + re.escape(labels[0]) + r"/"
        fields = [x for x in links if re.search(pattern, x["pointer"], re.I)]
        if len(fields) == 1 and len({x["pointer"].rsplit("/", 1)[-1] for x in links}) == 1:
            return fields[0], "named_mapping"
    if not fields or len({x["pointer"].rsplit("/", 1)[0] for x in fields}) != 1:
        return
    keys = {x["pointer"].rsplit("/", 1)[1]: x for x in fields}
    exploratory = re.compile(r"(?:^|_)(?:exploratory|secondary|posthoc|post_hoc)(?:_|$)", re.I)
    primary = [k for k in keys if not exploratory.search(k)]
    if len(primary) != 1 or len(keys) != len(fields):
        return
    name = primary[0]
    if not all(k == name or k.endswith("_" + name) for k in keys):
        return
    if re.search(
        r"exploratory|secondary|post.hoc|探索|事后|次要",
        header + " " + row.get("caption", ""),
        re.I,
    ):
        if len(keys) == 2 and re.search(r"exploratory|探索", header, re.I):
            alternative = next(k for k in keys if k != name)
            if "exploratory" in alternative:
                return keys[alternative], "exploratory_endpoint"
        return
    declared = meta.get("schema", {}).get("primary_endpoint", [])
    if declared and declared != [name]:
        return
    if declared == [name] or re.fullmatch(re.escape(name), header.strip(), re.I):
        return keys[name], "endpoint_name"
    # The column itself fixes the denominator. Match a count only if the
    # producer uses that field to compute the co-reported accuracy.
    den = re.fullmatch(r"(?:正确(?:数)?|correct)\s*/\s*(\d+)", header.strip(), re.I)
    if den and name == "correct":
        prefix = keys[name]["pointer"].rsplit("/", 1)[0]
        evidence = meta.get("endpoint_checks", {}).get(prefix + "/accuracy", {})
        if (
            evidence.get("status") == "agrees"
            and evidence["op"] == "ratio"
            and evidence.get("inputs") == [prefix + "/correct", prefix + "/n"]
            and evidence.get("input_values") == [keys[name]["source_value"], den[1]]
        ):
            return keys[name], "count_and_accuracy"
