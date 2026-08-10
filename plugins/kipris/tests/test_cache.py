from __future__ import annotations

import os
import time
from pathlib import Path

from kipris_mcp.cache import DiskCache


def test_cache_hit_miss_and_expiration(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path / "cache")
    key = cache.key({"q": "HBM"})
    assert cache.get_json("search", key, 60) is None
    path = cache.put_json("search", key, {"ok": True})
    assert cache.get_json("search", key, 60) == {"ok": True}
    old = time.time() - 120
    os.utime(path, (old, old))
    assert cache.get_json("search", key, 60) is None


def test_atomic_cache_file_is_valid_json(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path / "cache")
    key = cache.key("detail")
    cache.put_json("detail", key, {"number": "1020240001234"})
    assert cache.get_json("detail", key, None)["number"] == "1020240001234"
    assert not list((tmp_path / "cache" / "detail").glob(".*"))
