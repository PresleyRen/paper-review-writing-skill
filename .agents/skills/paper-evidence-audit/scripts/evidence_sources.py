"""Bounded local discovery. Never import project modules or execute manuscript text."""

from __future__ import annotations

import csv
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re

from claim_links import fields, leaves, unique
from panel_context import panel_rows
from experiment_context import dimensions
from lineage import metadata, plans
from table_schema import declarations, merge_protocol

SKIP = {
    "node_modules",
    "venv",
    "__pycache__",
    "vendor",
    "site-packages",
    "checkpoints",
    "cache",
    "datasets",
    "corpus",
    "sources",
    "archive",
    "archives",
    "raw",
    "predictions",
    "credentials",
    "secrets",
    "private",
    "third_party",
    "upstream",
    "reviews",
    "review",
    "submission",
    "submissions",
    "backups",
    "weights",
}
RESULT_DIR = re.compile(
    r"^(?:results?|outputs?|runs?|experiments?|metrics?|artifacts?|eval(?:uation)?s?|"
    r"benchmarks?|reports?|reproduction|analysis|reviews?|tables?|audit|实验|结果)(?:$|[-_])",
    re.I,
)
RESULT_FILE = re.compile(
    r"metrics?|result|scores?|summary|table|aggregate|performance|evaluation|comparison|统计|结果",
    re.I,
)
EXCLUDE = re.compile(
    r"(?:^|[-_.])(?:env|password|secret|credential|auth|token|tokenizer|config|keys?|prediction[s]?|"
    r"manifest|receipt|protocol|environment|plan|attempt|freeze|registry|claims|issues|sources|state|"
    r"dataset|request|response|log|metadata|sample|events|examples?|fixture|debug|reviews?|monitor|self-check|checks?)(?:[-_.]|$)",
    re.I,
)
PAPER = re.compile(
    r"^(?:main|paper|manuscript|working[-_]paper|results[-_]note|draft|article)(?:$|[-_.])",
    re.I,
)
MAX_FILE = 8 * 1024**2
MAX_TOTAL = 64 * 1024**2
MAX_FIELDS = 250000


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def local(root, rel):
    path = Path(rel)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("project-relative path required")
    out = root
    for part in path.parts:
        out /= part
        if out.is_symlink():
            raise ValueError("links are not inputs")
    return out


def read(path, limit=MAX_FILE):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("not a regular bounded file")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("oversized file")
    return raw


def read_result(path):
    # Aggregates can include detailed fold diagnostics. Give only standard result
    # names the larger allowance, subject to the same project budget.
    large = path.name.lower() in {"metrics.json", "results.json", "scores.csv", "metrics.csv"}
    return read(path, 32 * 1024**2 if large else MAX_FILE)


def decode(data):
    return json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique, parse_float=Decimal)


def layout(root):
    cfg = root / "research" / "PROJECT.json"
    if cfg.parent.is_symlink():
        return {}, ["skipped linked research directory"]
    if not cfg.exists():
        return {}, []
    try:
        obj = decode(read(local(root, "research/PROJECT.json")))
        for key in ("manuscript_paths", "evidence_roots", "evidence_files"):
            if not isinstance(obj.get(key, []), list):
                raise ValueError("expected list")
            for rel in obj.get(key, []):
                local(root, rel)
        local(root, obj.get("claims_file", "research/claims.tsv"))
        return obj, []
    except (ValueError, OSError, TypeError, AttributeError):
        return {}, ["invalid research/PROJECT.json"]


INDEX = re.compile(r"(?:^|[-_])(?:fact[-_]sheet|evidence[-_]index|sources|manifest)\.json$", re.I)
RUNTIME = re.compile(
    r"(?:elapsed|duration|wall|time|rss|memory|bytes|attempted|completed|fits|calls)",
    re.I,
)


def pointers(root, indexes, issues):
    """Read provenance references only within the already discovered project."""
    refs = {}
    for rel in sorted(indexes, key=lambda x: (x.count("/"), x))[:50]:
        try:
            raw = read(local(root, rel), 512 * 1024)
            obj = decode(raw)
            if not isinstance(obj, dict):
                continue
            reports = obj.get("source_reports", obj.get("evidence_files", {}))
            if isinstance(reports, dict):
                reports = list(reports.values())
            if not isinstance(reports, list):
                continue
            for item in reports[:200]:
                if not isinstance(item, dict) or not isinstance(item.get("path"), str):
                    continue
                sha = item.get("sha256")
                if isinstance(sha, str) and re.fullmatch("[a-fA-F0-9]{64}", sha):
                    ref = dict(index=rel, index_sha256=digest(raw), sha256=sha.lower())
                    refs.setdefault(item["path"], []).append(ref)
        except (OSError, TypeError, ValueError, RecursionError) as exc:
            issues.append(f"{rel}: ignored index ({exc})")
    return refs


def ledger_links(root, papers, issues):
    """Follow local result links only from ledgers explicitly naming an input draft."""
    if not papers:
        return {}
    candidates = [local(root, p) for p in papers if p.endswith(".md")]
    for name in ("research", "review", "reviews", "manuscript"):
        folder = root / name
        if folder.is_symlink() or not folder.is_dir():
            continue
        try:
            children = sorted(folder.iterdir())[:200]
        except OSError as exc:
            issues.append(f"{name}: cannot list ledgers ({exc})")
            continue
        dirs = [folder] + [
            d for d in children if not d.name.startswith(".") and not d.is_symlink() and d.is_dir()
        ]
        for sub in dirs:
            candidates.extend(
                f
                for f in sorted(sub.glob("*.md"))[:100]
                if re.search(
                    r"证据账|证据清单|evidence[-_]?(?:ledger|index|map)|claims?[-_]?(?:ledger|map)",
                    f.name,
                    re.I,
                )
            )
    result = {}
    for item in candidates[:32]:
        try:
            raw = read(item, 512 * 1024)
            targets = set()
            for href in re.findall(r"\]\(([^)\n]{1,400})\)", raw.decode("utf-8-sig"))[:600]:
                rel = Path(os.path.normpath(item.parent.relative_to(root) / href.split("#")[0]))
                if rel.is_absolute() or any(k.startswith(".") for k in rel.parts):
                    continue
                if any(k.lower() in SKIP - {"review", "reviews"} for k in rel.parts):
                    continue
                if rel.suffix.lower() not in {".md", ".tex", ".csv", ".json", ".tsv"}:
                    continue
                if local(root, rel).is_file():
                    targets.add(rel.as_posix())
            own = item.relative_to(root).as_posix()
            drafts = sorted((targets | {own}).intersection(papers))
            if not drafts:
                continue
            for target in sorted(targets):
                file = Path(target)
                if (
                    file.suffix.lower() not in {".csv", ".tsv", ".json"}
                    or EXCLUDE.search(file.name)
                    or "research-atlas" in file.parts
                    or INDEX.search(file.name)
                ):
                    continue
                if not (
                    RESULT_FILE.search(file.name)
                    or re.search(r"(?:^|[-_])audit[-_.]", file.name)
                    or any(RESULT_DIR.match(part) for part in file.parts[:-1])
                ):
                    continue
                result.setdefault(target, []).append(
                    dict(
                        ledger=item.relative_to(root).as_posix(),
                        sha256=digest(raw),
                        papers=drafts,
                        direct=own in papers,
                    )
                )
        except (OSError, ValueError) as exc:
            issues.append(f"{item.name}: ledger skipped ({exc})")
    return result


def split_result(name, names):
    """Paired evaluation exports beside a report, outside conventional run folders."""
    m = re.fullmatch(r"(.+?)([-_])(test|cal|calibration|validation|dev)\.json", name, re.I)
    if not m:
        return False
    peers = ("cal", "calibration", "validation", "dev") if m[3].lower() == "test" else ("test",)
    return any(m[1] + m[2] + split + ".json" in names for split in peers)


def inventory(root):
    cfg, issues = layout(root)
    preferred = [Path(p).parts for p in cfg.get("evidence_roots", [])]
    papers = {
        p for p in cfg.get("manuscript_paths", []) if Path(p).suffix.lower() in {".md", ".tex"}
    }
    files = []
    indexes = []
    explicit = set(cfg.get("evidence_files", []))
    count = 0

    def denied(exc):
        issues.append(f"unreadable directory: {Path(exc.filename).name}")

    for base, dirs, names in os.walk(root, onerror=denied):
        folder = Path(base)
        parts = folder.relative_to(root).parts
        count += len(names) + len(dirs)
        if count > 60000:
            issues.append("entry limit reached")
            break
        dirs[:] = sorted(
            d
            for d in dirs
            if not d.startswith(".")
            and d.lower() not in SKIP
            and not (folder / d).is_symlink()
            and len(parts) < 12
        )
        if len(parts) == 12:
            issues.append("depth limit reached")
        atlas = parts[:2] == ("research-atlas", "experiments")
        output = any(RESULT_DIR.match(d) for d in parts) or any(
            parts[: len(prefix)] == prefix for prefix in preferred
        )
        siblings = {
            n.casefold()
            for n in names
            if n.lower().endswith(".json")
            and not n.startswith(".")
            and not (folder / n).is_symlink()
        }
        for name in sorted(names):
            if name.startswith(".") or (folder / name).is_symlink():
                continue
            rel = (folder / name).relative_to(root).as_posix()
            suffix = Path(name).suffix.lower()
            if suffix in {".md", ".tex"} and (
                PAPER.search(name)
                or (
                    any(d.lower() in {"paper", "manuscript"} for d in parts)
                    and not re.search(
                        r"readme|agents|summary|notes|appendix|supplement|activity",
                        name,
                        re.I,
                    )
                )
            ):
                papers.add(rel)
            if atlas:
                if len(parts) == 5 and parts[3] == "runs" and name == "record.json":
                    files.append((0, rel))
                continue
            if "research-atlas" in parts:
                continue
            if INDEX.search(name):
                indexes.append(rel)
                continue
            if name == "receipt.json" and output:
                files.append((1, rel))
                continue
            if suffix not in {".csv", ".json", ".tsv"} or EXCLUDE.search(name):
                continue
            if (
                output
                or RESULT_FILE.search(name)
                or rel in explicit
                or split_result(name.casefold(), siblings)
                or re.search(r"(?:^|[-_])(?:audit|census)[-_].*\.json$", name, re.I)
            ):
                priority = (
                    1
                    if name.lower() in {"metrics.json", "results.json", "scores.csv"}
                    or rel in explicit
                    else 2 if RESULT_FILE.search(name) else 3
                )
                files.append((priority, rel))
    refs = pointers(root, indexes, issues)
    files = sorted((0 if rel in refs else tier, rel) for tier, rel in files)
    if len(indexes) > 50:
        issues.append("index limit reached")
    if len(files) > 1000:
        issues.append("file limit reached")
    return sorted(papers), [rel for _, rel in files[:1000]], issues, refs


def atlas_source(root, rel, allow_synthetic):
    p = local(root, rel)
    raw = read(p)
    if read(local(root, rel + ".sha256")).decode().strip() != digest(raw):
        raise ValueError("atlas checksum mismatch")
    r = decode(raw)
    e = r.get("evidence", {})
    if r.get("synthetic") is not False and not (allow_synthetic and r.get("synthetic") is True):
        raise ValueError("synthetic or unlabelled run")
    if (
        e.get("state") != "indexed"
        or r.get("run_id") != p.parent.name
        or r.get("experiment_id") != p.parents[2].name
        or (r.get("status"), r.get("external_status"))
        not in {("succeeded", None), ("imported", "succeeded")}
    ):
        raise ValueError("run is not eligible")
    name = e["source"]
    if name not in {"stdout.txt", "result.json", "imported-result.json"}:
        raise ValueError("invalid atlas artifact")
    source = read(p.parent / name)
    if digest(source) != e["sha256"] or e["sha256"] != r["files"][name]["sha256"]:
        raise ValueError("result checksum mismatch")
    measured = decode(source)
    if (
        measured["metrics"] != e["metrics"]
        or measured["status"] != "succeeded"
        or measured["synthetic"] is not r["synthetic"]
    ):
        raise ValueError("inconsistent measurement")
    plan = read(p.parents[2] / "plan.json")
    if digest(plan) != r["plan_sha256"]:
        raise ValueError("plan mismatch")
    declared = decode(plan)
    if (
        any(
            declared[k] != e[k]
            for k in ("primary_metric", "baselines", "data_split", "experimental_unit")
        )
        or declared["synthetic"] is not r["synthetic"]
    ):
        raise ValueError("plan metadata mismatch")
    meta = {key: r[key] for key in ("experiment_id", "run_id", "synthetic", "plan_sha256", "mode")}
    meta.update(
        result=name,
        result_sha256=e["sha256"],
        primary_metric=e["primary_metric"],
        baselines=e["baselines"],
        data_split=e["data_split"],
        experimental_unit=e["experimental_unit"],
    )
    return raw, meta, leaves(e["metrics"], "/evidence/metrics")


def snapshots(root):
    """Read only bounded result files. Used for pre/post tracking outside Atlas."""
    _, files, issues, _ = inventory(root)
    state = {}
    size = 0
    for rel in files:
        if rel.startswith("research-atlas/experiments/"):
            continue
        try:
            path = local(root, rel)
            raw = read_result(path)
            size += len(raw)
            if size > MAX_TOTAL:
                issues.append("total size limit reached")
                break
            state[rel] = digest(raw)
        except (ValueError, OSError) as exc:
            issues.append(f"{rel}: {exc}")
    return state, issues


def tracking(root):
    """Prefer exact observed content over inferring success from a filename."""
    history = {}
    folder = local(root, ".paper-evidence")
    if folder.exists():
        for run in sorted(folder.iterdir()):
            if run.name == ".reserve" or run.is_symlink() or not run.is_dir():
                continue
            p = run / "receipt.json"
            if not p.is_file():
                raise ValueError("tracked run incomplete, check receipts before linking")
            receipt = decode(read(p))
            if (
                not isinstance(receipt, dict)
                or receipt.get("id") != run.name
                or not isinstance(receipt.get("changed"), dict)
                or type(receipt.get("returncode")) is not int
            ):
                raise ValueError("run receipt identity mismatch")
            for rel, sha in receipt["changed"].items():
                code = receipt["returncode"]
                if rel in receipt.get("uncertain", []):
                    code = None
                history[rel] = (sha, code, receipt["id"])
    return history


def eligible(row, allow_synthetic):
    if not isinstance(row, dict):
        return True
    status = str(row.get("status", row.get("execution_state", ""))).strip().lower()
    if status in {
        "failed",
        "error",
        "cancelled",
        "canceled",
        "timed_out",
        "timeout",
        "interrupted",
        "incomplete",
        "running",
        "pending",
        "launch_failed",
        "aborted",
    }:
        return False
    flag = str(row.get("synthetic", False)).strip().lower()
    return flag in ("false", "0") or (allow_synthetic and flag in ("true", "1"))


def duplicate_rows(data, meta):
    # Equal *measurements* do not establish duplicate observations. Require an
    # explicit observation identity and identical complete records in one array.
    repeated = {}
    threshold_rows = {}
    dimensions = {}

    def walk(obj, path):
        if isinstance(obj, list):
            first = {}
            for i, row in enumerate(obj):
                if not isinstance(row, dict):
                    continue
                prefix = f"{path}/{i}"
                # Preserve literal composite configuration IDs. They are labels,
                # never filenames and never numeric measurements.
                labels = [
                    v
                    for k, v in row.items()
                    if k
                    in (
                        "config_id",
                        "condition_id",
                        "id",
                        "config",
                        "configuration",
                        "model",
                        "method",
                        "policy",
                        "rule",
                    )
                    and isinstance(v, str)
                    and re.fullmatch(r"[\w./+ -]{1,128}", v)
                ]
                if labels and len(dimensions) < 10000:
                    dimensions[prefix] = labels
                # Same configuration and observations at different thresholds
                # describe related checks. Never infer independent replications.
                if (
                    "threshold" in row
                    and any(row.get(k) for k in ("config", "model", "method"))
                    and isinstance(row["threshold"], (str, int, Decimal))
                ):
                    vector = sorted(
                        (k, v) for k, v in row.items() if k not in ("threshold", "checks")
                    )
                    group = digest(repr((path, vector)).encode())
                    threshold_rows[prefix] = [group, str(row["threshold"])]
                if any(
                    row.get(k) for k in ("measurement_id", "observation_id", "record_id", "run_id")
                ):
                    key = digest(repr(sorted(row.items())).encode())
                    if key in first:
                        repeated[first[key]] = repeated[prefix] = first[key]
                    else:
                        first[key] = prefix
                walk(row, prefix)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, (dict, list)):
                    walk(v, path + "/" + k.replace("~", "~0").replace("/", "~1"))

    walk(data, "")
    if dimensions:
        meta["dimensions"] = dimensions
    if repeated:
        meta["repeat_rows"] = repeated
    if threshold_rows:
        meta["threshold_rows"] = threshold_rows


def eligible_tree(data, allow_synthetic):
    """Keep indices stable even for failed rows nested below a successful root."""
    if isinstance(data, dict):
        if not eligible(data, allow_synthetic):
            return None
        return {k: eligible_tree(v, allow_synthetic) for k, v in data.items()}
    if isinstance(data, list):
        return [eligible_tree(v, allow_synthetic) for v in data]
    return data


def parsed(raw, rel, allow_synthetic):
    meta = {}
    if rel.lower().endswith(".json"):
        data = decode(raw)
        if isinstance(data, dict):
            meta["schema"] = declarations(data)
            for k in (
                "experiment_id",
                "run_id",
                "version",
                "experiment_version",
                "revision",
                "commit",
                "git_commit",
                "dataset_version",
            ):
                v = data.get(k)
                if type(v) in (str, int) and re.fullmatch(r"[A-Za-z0-9._-]{1,128}", str(v)):
                    meta[k] = str(v)
            mapping = data.get("primary_activation_mapping")
            if (
                isinstance(mapping, dict)
                and len(mapping) <= 100
                and all(isinstance(v, str) and len(v) <= 80 for v in mapping.values())
            ):
                meta["primary_activation_mapping"] = mapping
            if "synthetic" in data and type(data["synthetic"]) is not bool:
                raise ValueError("invalid synthetic flag")
            if data.get("synthetic") is True and not allow_synthetic:
                raise ValueError("synthetic")
            if "synthetic" in data:
                meta["synthetic"] = data["synthetic"]
            if not eligible(data, allow_synthetic):
                raise ValueError("unsuccessful or incomplete result")
        elif isinstance(data, list):
            # Keep original array offsets, even for excluded records.
            data = [r if eligible(r, allow_synthetic) else None for r in data]
        if Path(rel).name == "receipt.json":
            if not isinstance(data, dict):
                raise ValueError("expected run receipt")
            data = {
                k: v for k, v in data.items() if RUNTIME.search(k) and isinstance(v, (int, Decimal))
            }
        data = eligible_tree(data, allow_synthetic)
        meta["panels"] = panel_rows(data)
        meta["axes"] = dimensions(data)
        meta["calculations"] = plans(data)
        # Large arrays can exhaust the field budget before the run summary.
        if isinstance(data, dict):
            data = dict(sorted(data.items(), key=lambda pair: isinstance(pair[1], list)))
        meta["lineage"] = metadata(data)
        duplicate_rows(data, meta)
        entries = leaves(
            {k: v for k, v in data.items() if k != "aggregations"}
            if isinstance(data, dict)
            else data
        )
    else:
        axes = meta["axes"] = {}

        def capture(index, row):
            if len(axes) < 10000:
                data = dimensions(row)
                if "" in data:
                    axes["/" + str(index)] = data[""]

        entries = fields(
            raw.decode("utf-8-sig"),
            rel,
            [],
            row_filter=lambda r: eligible(r, allow_synthetic),
            on_row=capture,
        )
    return meta, entries


def index_rows(entries):
    rows = []
    for ptr, labels, value in entries:
        if re.search(
            r"(?:^|[/_])(?:ids?|hashes|sha256|audit|timestamps?|source_line(?:_one_based)?|line_number|column_number)(?:/|$)",
            ptr,
            re.I,
        ):
            continue
        if len(rows) >= 40000:
            return rows, True
        if abs(value.adjusted()) < 100:
            rows.append((ptr, labels, value))
    return rows, False


def discover(root, allow_synthetic=False, *, papers=(), cache=None):
    notes = []
    manuscripts, files, issues, refs = inventory(root)
    linked = ledger_links(root, papers or (manuscripts if len(manuscripts) == 1 else ()), notes)
    if linked:
        files = list(dict.fromkeys([*linked, *files]))
        if len(files) > 1000:
            issues.append("file limit reached after linked results")
            files = files[:1000]
    issues.extend(notes)
    history = tracking(root)
    files.sort(key=lambda k: k not in history)
    sources, records = {}, []
    size = 0
    for rel in files:
        start = len(records)
        try:
            if rel.startswith("research-atlas/experiments/"):
                raw, meta, entries = atlas_source(root, rel, allow_synthetic)
                checksum = digest(raw)
                size += len(raw)
                if size > MAX_TOTAL:
                    issues.append("total size limit reached")
                    break
                rows, partial = index_rows(entries)
            else:
                path = local(root, rel)
                if path.stat().st_size + size > MAX_TOTAL:
                    issues.append(f"{rel}: total size limit reached")
                    continue
                raw = read_result(path)
                checksum = digest(raw)
                size += len(raw)
                meta = {"origin": "existing", "execution": "unknown"}
                if rel in history:
                    sha, code, run = history[rel]
                    if code != 0 or checksum != sha:
                        raise ValueError("unsuccessful or changed tracked output")
                    meta = {
                        "origin": "tracked",
                        "run_id": run,
                        "execution": "exit_zero",
                    }
                if rel in refs:
                    valid = [v for v in refs[rel] if v["sha256"] == checksum]
                    if not valid:
                        raise ValueError("source index checksum mismatch")
                    meta["references"] = valid
                slot = cache.slot(root, rel, allow_synthetic) if cache else None
                try:
                    saved = cache.load(slot, checksum) if cache else None
                except (OSError, ValueError) as error:
                    issues.append(f"{rel}: cache bypassed ({error})")
                    saved = slot = None
                if saved is None:
                    declared, entries = parsed(raw, rel, allow_synthetic)
                    rows, partial = index_rows(entries)
                    if slot:
                        try:
                            cache.save(slot, checksum, declared, rows, partial)
                        except OSError as error:
                            issues.append(f"{rel}: cache write skipped ({error})")
                else:
                    declared, rows, partial = saved
                for k in (
                    "repeat_rows",
                    "threshold_rows",
                    "dimensions",
                    "calculations",
                    "lineage",
                    "axes",
                    "panels",
                ):
                    if k in declared:
                        meta[k] = declared.pop(k)
                schema = declared.pop("schema", {})
                parts = Path(rel).parts
                if "runs" in parts and Path(rel).name in (
                    "metrics.json",
                    "results.json",
                    "summary.json",
                ):
                    config = Path(*parts[: parts.index("runs")]) / "protocol.json"
                    try:
                        path = local(root, config)
                        if path.is_file():
                            body = read(path, 512 * 1024)
                            proto = declarations(decode(body))
                            if proto:
                                merge_protocol(schema, proto)
                                schema["protocol"] = {"path": str(config), "sha256": digest(body)}
                    except (ValueError, OSError, RecursionError) as exc:
                        issues.append(f"{config}: ignored protocol ({exc})")
                if schema:
                    meta["schema"] = schema
                if declared:
                    meta["declared"] = declared
                    if "synthetic" in declared:
                        meta["synthetic"] = declared["synthetic"]
                if rel in linked:
                    meta["ledgers"] = linked[rel]
            if partial:
                issues.append(f"{rel}: per-file field limit reached")
            remaining = MAX_FIELDS - len(records)
            records.extend((rel, *r) for r in rows[:remaining])
            # A receipt may contain only input digests and a status. Keep it
            # for provenance without adding any numeric matching candidates.
            if len(records) != start or meta.get("lineage", {}).get("parent_hashes"):
                sources[rel] = dict(meta, sha256=checksum, fields=len(records) - start)
            if len(records) >= MAX_FIELDS:
                issues.append("field limit reached")
                break
        except (
            OSError,
            ValueError,
            TypeError,
            ArithmeticError,
            KeyError,
            AttributeError,
            csv.Error,
            RecursionError,
        ) as exc:
            del records[start:]
            issues.append(f"{rel}: {exc}")
    # Only inspect bounded result receipts beside an explicitly selected
    # review. No fields from these otherwise excluded files enter ranking.
    folders = {
        Path(p).parent for p in papers if Path(p).parent in (Path("reviews"), Path("review"))
    }
    remaining = min(32, 1000 - len(files))
    for folder in sorted(folders):
        try:
            with os.scandir(local(root, folder)) as entries:
                for index, entry in enumerate(entries):
                    if index >= 2000 or remaining <= 0:
                        issues.append(f"{folder}: audit receipt limit reached")
                        break
                    if not re.fullmatch(
                        r"(?:result|metrics)[-_]audit[\w.-]*\.json", entry.name, re.I
                    ) or EXCLUDE.search(entry.name):
                        continue
                    rel = str(folder / entry.name)
                    if rel in sources or entry.is_symlink():
                        continue
                    remaining -= 1
                    try:
                        raw = read(local(root, rel), min(MAX_TOTAL - size, 512 * 1024))
                        size += len(raw)
                        obj = decode(raw)
                        if not isinstance(obj, dict) or not eligible(obj, allow_synthetic):
                            continue
                        meta = metadata(obj)
                        if meta.get("parent_hashes"):
                            sources[rel] = dict(
                                origin="digest_only",
                                execution="unknown",
                                lineage=meta,
                                sha256=digest(raw),
                                fields=0,
                            )
                    except (OSError, ValueError, RecursionError) as exc:
                        issues.append(f"{rel}: {exc}")
        except OSError as exc:
            issues.append(f"{folder}: {exc}")
    return manuscripts, sources, records, issues
