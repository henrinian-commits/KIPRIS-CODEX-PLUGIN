"""Environment-only configuration for the local server."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _int_env(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return max(minimum, min(maximum, value))


def _default_cache_dir() -> Path:
    local_app_data = os.getenv("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "KIPRIS-MCP" / "cache"
    return Path.home() / ".cache" / "kipris-mcp"


@dataclass(frozen=True, slots=True)
class Settings:
    api_key: str
    base_url: str
    cache_dir: Path
    search_ttl_seconds: int
    detail_ttl_seconds: int
    drawing_ttl_seconds: int
    connect_timeout_seconds: int
    read_timeout_seconds: int
    max_retries: int
    max_xml_bytes: int
    max_download_bytes: int
    max_pdf_pages: int
    max_tool_chars: int

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            api_key=os.getenv("KIPRIS_API_KEY", "").strip(),
            base_url="https://plus.kipris.or.kr/kipo-api/kipi",
            cache_dir=Path(os.getenv("KIPRIS_CACHE_DIR", str(_default_cache_dir()))),
            search_ttl_seconds=_int_env("KIPRIS_SEARCH_CACHE_TTL_SECONDS", 1_200, 60, 86_400),
            detail_ttl_seconds=_int_env("KIPRIS_DETAIL_CACHE_TTL_SECONDS", 604_800, 300, 2_592_000),
            drawing_ttl_seconds=_int_env(
                "KIPRIS_DRAWING_CACHE_TTL_SECONDS", 2_592_000, 300, 31_536_000
            ),
            connect_timeout_seconds=_int_env("KIPRIS_CONNECT_TIMEOUT_SECONDS", 10, 1, 60),
            read_timeout_seconds=_int_env("KIPRIS_READ_TIMEOUT_SECONDS", 30, 1, 180),
            max_retries=_int_env("KIPRIS_MAX_RETRIES", 3, 1, 5),
            max_xml_bytes=_int_env("KIPRIS_MAX_XML_BYTES", 5_000_000, 100_000, 20_000_000),
            max_download_bytes=_int_env(
                "KIPRIS_MAX_DOWNLOAD_BYTES", 100_000_000, 1_000_000, 250_000_000
            ),
            max_pdf_pages=_int_env("KIPRIS_MAX_PDF_PAGES", 1_000, 1, 3_000),
            max_tool_chars=_int_env("KIPRIS_MAX_TOOL_CHARS", 24_000, 2_000, 50_000),
        )
