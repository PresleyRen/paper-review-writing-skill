"""Conservative experiment roles. A shared number never supplies a missing role."""

import re
from decimal import Decimal

PARTITIONS = {
    "development": r"dev(?:elopment)?|开发",
    "calibration": r"calib(?:ration)?|校准",
    "validation": r"val(?:idation)?|验证集",
    "test": r"test(?:ing)?|测试集",
    "train": r"train(?:ing)?|训练集",
}
AXES = {
    "dataset",
    "task",
    "model",
    "method",
    "policy",
    "split",
    "seed",
    "fold",
    "unit",
    "aggregation",
    "condition",
    "group",
    "metric",
    "denominator",
    "threshold",
}


def partitions(text):
    return {
        name
        for name, pattern in PARTITIONS.items()
        for latin, zh in [pattern.split("|")]
        if re.search(r"(?<![a-z])(?:" + latin + r")(?![a-z])", text, re.I) or zh in text
    }


def local_partition(line, column):
    """A second arm may share punctuation and the same printed count."""
    pieces = re.split(r"[。;；，、!?]|\.(?=\s)|,(?!\d)", line[: column - 1])[-1]
    tail = re.split(r"[。;；，、!?]|\.(?=\s)|,(?!\d)", line[column - 1 :])[0]
    phases = partitions(pieces + tail)
    if len(phases) == 1:
        return phases
    # A broader validation set may be explicitly subdivided for calibration.
    if phases in ({"validation", "calibration"}, {"validation", "development"}) and re.search(
        r"validation内|验证集内", pieces, re.I
    ):
        return phases - {"validation"}
    return set()


def dimensions(obj):
    """Retain explicit row axes separately from aliases used for fuzzy search."""
    out = {}

    def walk(row, path, depth):
        if depth > 10 or len(out) >= 10000:
            return
        if isinstance(row, dict):
            fields = {
                key: str(v)
                for key, v in row.items()
                if key in AXES
                and isinstance(v, (str, int, float, Decimal))
                and not isinstance(v, bool)
                and re.fullmatch(r"[\w./+ -]{1,96}", str(v))
            }
            if fields:
                out[path] = fields
            for key, child in row.items():
                if isinstance(child, (list, dict)):
                    walk(child, path + "/" + key.replace("~", "~0").replace("/", "~1"), depth + 1)
        elif isinstance(row, list):
            for i, child in enumerate(row):
                if isinstance(child, (list, dict)):
                    walk(child, path + "/" + str(i), depth + 1)

    walk(obj, "", 0)
    return out


def profile(pointer, source):
    parts = pointer.split("/")[1:]
    leaf = parts[-1].casefold()
    axes = {}
    scope = source.get("axes", {})
    for i, part in enumerate(parts):
        axes.update(scope.get("/" + "/".join(parts[:i]) if i else "", {}))
        if (
            i
            and parts[i - 1] in {"datasets", "methods", "models", "policies", "tasks", "splits"}
            and not part.isdigit()
        ):
            axes[{"policies": "policy"}.get(parts[i - 1], parts[i - 1][:-1])] = part
    split = partitions(pointer) | partitions(axes.get("split", ""))
    unit = source.get("schema", {}).get("units", {}).get(parts[-1]) or axes.get("unit")
    role = "unknown"
    for name, pattern in (
        ("interval", r"(?:ci|lower|upper|interval|stderr|std)"),
        ("setting", r"(?:seed|epoch|threshold|cutoff|fold|batch|roster|rank)"),
        ("contrast", r"(?:diff|difference|delta|change|gain)"),
        ("rate", r"(?:accuracy|recall|precision|fraction|rate|f1)"),
        ("resource", r"(?:seconds|bytes|latency|memory|milliseconds)"),
        ("count", r"(?:n|total|count|requests|samples|calls|positive|negative)"),
    ):
        if re.search(r"(?:^|_)" + pattern + r"(?:_|$)", leaf):
            role = name
            break
    return dict(
        metric=axes.get("metric", parts[-1]),
        role=role,
        partitions=sorted(split),
        axes=axes,
        unit=unit,
        version=source.get("identity", {}),
    )


def paired_label(line, column):
    """A pair such as '18 POS + 18 NEG' supplies two distinct class names."""
    for m in re.finditer(
        r"(?<![\d.])(\d+)\s+([A-Z]{2,10})\s*[\+＋]\s*(\d+)\s+([A-Z]{2,10})(?![a-zA-Z])", line
    ):
        if m[2] != m[4]:
            if column == m.start(1) + 1:
                return m[2].lower(), m[4].lower()
            if column == m.start(3) + 1:
                return m[4].lower(), m[2].lower()
    return None


def numeric_role(line, column, raw):
    after = line[column - 1 + len(raw) :]
    if re.match(r"\s*(s\b|秒)", after, re.I):
        return "seconds"
    if re.match(r"\s*(ms\b|毫秒)", after, re.I):
        return "ms"
    if re.match(r"\s*(bytes?\b|字节)", after, re.I):
        return "bytes"
    return None
