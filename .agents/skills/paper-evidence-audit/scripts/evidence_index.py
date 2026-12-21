"""Private, optional cache for parsed fields. Always re-read and hash the inputs."""

from __future__ import annotations
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

# Increment for incompatible changes to discovery, row filtering or labels.
FORMAT = 7
LIMIT = 24 * 1024 * 1024


class FieldIndex:
    def __init__(self, directory, roots):
        path = Path(directory).absolute()
        if path.is_symlink() or any(p.is_symlink() for p in path.parents):
            raise ValueError("use a physical cache directory")
        path = path.resolve()
        if path in {Path.home(), Path(path.anchor)} or any(
            path.is_relative_to(r.resolve()) for r in roots
        ):
            raise ValueError("choose a private cache directory outside study roots")
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.name == "posix" and (
            path.stat().st_mode & 0o077 or path.stat().st_uid != os.getuid()
        ):
            raise ValueError("cache must be private to the current user")
        self.path = path
        self.stats = dict(reused=0, parsed=0, invalid=0, oversize=0)

    def slot(self, root, name, synthetic):
        key = json.dumps([str(root), name, synthetic], ensure_ascii=True).encode()
        return self.path / (sha256(key).hexdigest() + ".fields")

    def load(self, path, checksum):
        if path.is_symlink():
            raise ValueError("linked cache entry")
        if path.is_file():
            try:
                if path.stat().st_size > LIMIT:
                    raise ValueError("oversized cache")
                head, payload = path.read_bytes().split(b"\n", 1)
                if sha256(payload).hexdigest().encode() != head:
                    raise ValueError("damaged cache")
                version, sha, meta, fields, partial = json.loads(payload)
                if version == FORMAT and sha == checksum:
                    rows = [(k, tuple(tags), Decimal(value)) for k, tags, value in fields]
                    self.stats["reused"] += 1
                    return meta, rows, partial
            except (ValueError, TypeError, InvalidOperation, RecursionError):
                self.stats["invalid"] += 1
        self.stats["parsed"] += 1
        return None

    def save(self, path, checksum, meta, rows, partial):
        data = json.dumps(
            [FORMAT, checksum, meta, rows, partial], default=str, separators=(",", ":")
        ).encode()
        if len(data) + 65 > LIMIT:
            self.stats["oversize"] += 1
            return
        with NamedTemporaryFile(dir=self.path, delete=False) as stream:
            tmp = Path(stream.name)
            try:
                stream.write(sha256(data).hexdigest().encode() + b"\n" + data)
                stream.close()
                os.replace(tmp, path)
            finally:
                tmp.unlink(missing_ok=True)
