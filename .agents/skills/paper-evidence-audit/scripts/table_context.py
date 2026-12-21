"""Use explicit ordered axes and repeated method keys to narrow tied candidates."""

import re
from collections import defaultdict


def ordered_axis(header, cell, index):
    labels = re.split(r"\s*(?:→|->)\s*", header)
    values = re.split(r"\s*(?:→|->)\s*", cell)
    if len(values) < 2 or len(labels) != len(values) or index >= len(values):
        return None
    if not all(re.fullmatch(r"[+−-]?\d+(?:\.\d+)?%?", v) for v in values):
        return None
    m = re.search(r"(?:^|[\s=])(\d+)$", labels[0])
    if not m:
        return None
    labels[0] = m[1]
    labels = ["all" if x.lower() in ("全长", "all", "full") else x for x in labels]
    if len(set(labels)) != len(labels) or not all(re.fullmatch(r"\d+|all", x) for x in labels):
        return None
    return labels, labels[index]


def narrow(rows):
    """Abstain across sources, versions, groups, units or truncated candidate sets."""
    supported = defaultdict(set)
    groups = defaultdict(list)
    for r in rows:
        if not r.get("table"):
            continue
        groups[r["line"], r["cell"]].append(r)
        if r["status"] == "candidate" and len(r["links"]) == 1:
            x = r["links"][0]
            parent, _, leaf = x["pointer"].rpartition("/")
            prefix = leaf.split("_")[0]
            if "_" in leaf and r.get("row", "").split()[:1] == [prefix]:
                supported[r["line"], x["source"], parent, prefix].add(x["source_value"])
    for group in groups.values():
        for i, r in enumerate(group):
            links = r["links"]
            if (
                r["status"] != "ambiguous"
                or r["tied"] != len(links)
                or r.get("method_group")
                or r.get("conflicting_declarations")
                or r.get("binding") == "unordered"
                or r.get("excluded")
                or len(links) < 2
            ):
                continue
            scope = {(x["source"], x["pointer"].rpartition("/")[0], x["scale"]) for x in links}
            if len(scope) != 1:
                continue
            src, parent, _ = scope.pop()
            leaves = [x["pointer"].split("/")[-1] for x in links]
            axis = ordered_axis(r["header"], r["cell_text"], i)
            hit = []
            if axis and len(group) == len(axis[0]):
                keys = [re.fullmatch(r"([A-Za-z][A-Za-z_]*?)(\d+|all)", s, re.I) for s in leaves]
                if not all(keys) or len({k[1] for k in keys}) != 1:
                    continue
                if not all(k[2].lower() in axis[0] for k in keys):
                    continue

                # Verify the complete ordered panel, including non-tied cells.
                def matches(cell, label):
                    return any(
                        x["source"] == src
                        and x["pointer"].rpartition("/")[0] == parent
                        and x["pointer"].split("/")[-1].lower() == (keys[0][1] + label).lower()
                        for x in cell["links"]
                    )

                if not all(matches(cell, label) for cell, label in zip(group, axis[0])):
                    continue
                hit = [x for k, x in zip(keys, links) if k[2].lower() == axis[1]]
                reason = "ordered_axis"
            elif all("_" in x for x in leaves) and len({x.partition("_")[2] for x in leaves}) == 1:
                key = r["row"].split()[:1]
                if not key or len(supported[r["line"], src, parent, key[0]]) < 2:
                    continue
                hit = [x for s, x in zip(leaves, links) if s.startswith(key[0] + "_")]
                reason = "corroborated_row_key"
            if len(hit) == 1:
                r.update(
                    status="candidate",
                    links=hit,
                    tied=1,
                    resolution=reason,
                    alternatives=links,
                )
    return rows


def separate_fraction(ranked, role):
    """Require complementary field names within one record for equal counts."""
    from evidence_context import role_match

    pairs = []
    fields = defaultdict(dict)
    for entry in ranked:
        link = entry[1]
        parent, _, name = link["pointer"].rpartition("/")
        if link["scale"] == 1:
            fields[link["source"], parent][name.lower()] = entry
    for group in fields.values():
        for name, entry in group.items():
            totals = []
            if role_match("numerator", name):
                totals = [v for k, v in group.items() if role_match("denominator", k)]
            elif re.match(r"^(?:positive|improved|successful|passed|correct|covered)_", name):
                noun = name.rsplit("_", 1)[-1]
                if noun in {
                    "cases",
                    "tasks",
                    "conditions",
                    "items",
                    "examples",
                    "trials",
                    "queries",
                    "samples",
                    "runs",
                    "datasets",
                }:
                    totals = [group[k] for k in (noun, "total_" + noun) if k in group]
            pairs.extend((entry, total) for total in totals)
    if len(pairs) != 1:
        return []
    return [pairs[0][0 if role == "numerator" else 1]]
