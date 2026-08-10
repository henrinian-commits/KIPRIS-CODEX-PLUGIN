"""Persistent local usage estimates; KIPRIS does not expose account usage here."""

from __future__ import annotations

import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .cache import DiskCache


def _new_stats() -> dict[str, Any]:
    current_month = datetime.now(UTC).strftime("%Y-%m")
    return {
        "estimate_only": True,
        "month": current_month,
        "updated_at": None,
        "tool_calls": {},
        "api_calls": {
            "total": 0,
            "search": 0,
            "detail": 0,
            "fulltext_lookup": 0,
            "drawing_lookup": 0,
        },
        "cache": {"hit": 0, "miss": 0},
    }


class UsageStats:
    def __init__(self, cache: DiskCache):
        self.cache = cache
        self.path: Path = cache.file_path("meta", "usage", ".json")
        self.lock = threading.Lock()

    def _load(self) -> dict[str, Any]:
        value = self.cache.get_json("meta", "usage", ttl_seconds=None)
        if not isinstance(value, dict):
            return _new_stats()
        if value.get("month") != datetime.now(UTC).strftime("%Y-%m"):
            return _new_stats()
        return value

    def _save(self, stats: dict[str, Any]) -> None:
        stats["updated_at"] = datetime.now(UTC).isoformat()
        self.cache.put_json("meta", "usage", stats)

    def tool(self, name: str) -> None:
        with self.lock:
            stats = self._load()
            calls = stats.setdefault("tool_calls", {})
            calls[name] = int(calls.get(name, 0)) + 1
            self._save(stats)

    def api(self, category: str) -> None:
        with self.lock:
            stats = self._load()
            calls = stats.setdefault("api_calls", {})
            calls["total"] = int(calls.get("total", 0)) + 1
            calls[category] = int(calls.get(category, 0)) + 1
            self._save(stats)

    def cache_event(self, hit: bool) -> None:
        with self.lock:
            stats = self._load()
            cache = stats.setdefault("cache", {})
            key = "hit" if hit else "miss"
            cache[key] = int(cache.get(key, 0)) + 1
            self._save(stats)

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            stats = self._load()
        stats["cached_pdf_count"] = self.cache.pdf_count()
        stats["cache_location"] = str(self.cache.root)
        stats["note"] = (
            "Local estimate only. KIPRIS account-level remaining quota is not exposed by this tool."
        )
        return stats
