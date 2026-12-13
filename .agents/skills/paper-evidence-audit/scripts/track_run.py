#!/usr/bin/env python3
"""Run one authorized command and record observed result-file changes locally."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from auto_evidence import scan
from evidence_sources import digest, local, read, snapshots, tracking


def now():
    return datetime.now(timezone.utc)


def save(root, run, name, payload):
    dest = local(root, Path(".paper-evidence") / run / name)
    with dest.open("x", encoding="utf8") as out:
        json.dump(payload, out, ensure_ascii=False, indent=2, default=str)
        out.write("\n")


def provenance(root, argv):
    meta = {"argv_sha256": digest(json.dumps(argv, ensure_ascii=True).encode())}
    if (root / ".git").exists():
        try:
            git = subprocess.run(
                ["git", "rev-parse", "--verify", "HEAD"],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=5,
                check=True,
            )
            meta["git_head"] = git.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            meta["git_head"] = None
    # Never store command lines, stdout or environment values in the receipt.
    for arg in argv[:2]:
        if arg.endswith(".py"):
            try:
                meta["script_sha256"] = digest(read(local(root, arg)))
            except (ValueError, OSError):
                meta["script_sha256"] = None
            break
    return meta


def track(root, argv, papers=None, extra=(), workspace=None):
    root = root.resolve(strict=True)
    if not root.is_dir() or root.parent == root or root == Path.home():
        raise ValueError("select a specific project directory")
    folder = local(root, ".paper-evidence")
    folder.mkdir(mode=0o700, exist_ok=True)
    ignore = local(root, ".paper-evidence/.gitignore")
    if not ignore.exists():
        with ignore.open("x") as stream:
            stream.write("*\n")
    # Reserve atomically. Pending or interrupted runs stop subsequent writers.
    lock = folder / ".reserve"
    lock.mkdir(mode=0o700)
    try:
        tracking(root)
        run = now().strftime("%Y%m%dT%H%M%S%fZ-") + uuid4().hex[:10]
        directory = folder / run
        directory.mkdir(mode=0o700)
    finally:
        lock.rmdir()
    print(f"Run directory {directory}", file=sys.stderr, flush=True)
    before, warnings = snapshots(root)
    meta = provenance(root, argv)
    meta.update(id=run, started=now().isoformat())
    try:
        code = subprocess.run(argv, cwd=root, shell=False).returncode
    except KeyboardInterrupt:
        code = 130
    except OSError as exc:
        code = 127
        meta["launch_error"] = type(exc).__name__
        print(f"Launch failed ({type(exc).__name__})", file=sys.stderr)
    meta.update(finished=now().isoformat(), returncode=code)
    after, issues = snapshots(root)
    changed = {k: v for k, v in after.items() if v != before.get(k)}
    # Inventory truncation can make a previously unseen file appear new.
    partial = any("limit reached" in w for w in warnings)
    uncertain = [
        k
        for k in changed
        if k not in before and (partial or any(w.startswith(k + ":") for w in warnings))
    ]
    meta.update(
        changed=changed,
        uncertain=uncertain,
        no_longer_seen=sorted(before.keys() - after.keys()),
        before_issues=warnings,
        after_issues=issues,
    )
    save(root, run, "receipt.json", meta)
    if code:
        return code if code > 0 else 128 - code
    if changed.keys() - set(uncertain):
        report = scan(root, papers, extra, workspace=workspace)
        eligible = [
            k
            for k, m in report.get("sources", {}).items()
            if k.startswith("p1:") and m.get("origin") == "tracked" and m.get("run_id") == run
        ]
        report.update(run_id=run, run_sources=eligible)
        save(root, run, "links.json", report)
        print(
            f"{report['status']}, {len(eligible)} indexed files from this run",
            file=sys.stderr,
        )
    else:
        print("No confidently changed outputs in scope", file=sys.stderr)
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path.cwd())
    p.add_argument("--paper", action="append")
    p.add_argument("--workspace", type=Path)
    p.add_argument("--also-root", type=Path, action="append", default=[])
    p.add_argument("cmd", nargs=argparse.REMAINDER)
    a = p.parse_args()
    if len(a.cmd) < 2 or a.cmd[0] != "--":
        p.error("expected -- executable [args...]")
    try:
        return track(a.root, a.cmd[1:], a.paper, a.also_root, a.workspace)
    except (ValueError, OSError, TypeError, ArithmeticError, RecursionError) as exc:
        print(
            f"Recording error, inspect the receipt before retrying: {exc}",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
