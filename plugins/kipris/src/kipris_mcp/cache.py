"""Small persistent cache with atomic writes and namespace isolation."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from contextlib import suppress
from pathlib import Path
from typing import Any

from .security import safe_join


class DiskCache:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def key(payload: Any) -> str:
        encoded = json.dumps(
            payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def _path(self, namespace: str, key: str, suffix: str = ".json") -> Path:
        return safe_join(self.root, namespace, f"{key}{suffix}")

    def get_json(self, namespace: str, key: str, ttl_seconds: int | None) -> Any | None:
        path = self._path(namespace, key)
        try:
            stat = path.stat()
            if ttl_seconds is not None and time.time() - stat.st_mtime > ttl_seconds:
                return None
            return json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, json.JSONDecodeError):
            return None

    def put_json(self, namespace: str, key: str, value: Any) -> Path:
        path = self._path(namespace, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8")
        self._atomic_write(path, data)
        return path

    def file_path(self, namespace: str, key: str, suffix: str) -> Path:
        path = self._path(namespace, key, suffix)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    @staticmethod
    def _atomic_write(path: Path, data: bytes) -> None:
        fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, path)
        finally:
            with suppress(FileNotFoundError):
                os.unlink(temp_name)

    def pdf_count(self) -> int:
        pdf_root = safe_join(self.root, "pdf")
        if not pdf_root.exists():
            return 0
        return sum(1 for path in pdf_root.glob("*.pdf") if path.is_file())
