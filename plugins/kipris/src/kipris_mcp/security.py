"""Secret redaction and untrusted-input validation."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from urllib.parse import SplitResult, urlsplit, urlunsplit

from .errors import ValidationError

ALLOWED_DOWNLOAD_HOSTS = {
    "plus.kipris.or.kr",
    "file.kipris.or.kr",
    "kpat.kipris.or.kr",
}
PATENT_NUMBER_RE = re.compile(r"^[A-Za-z]{0,2}\d{7,20}$")
SAFE_TOKEN_RE = re.compile(r"[^A-Za-z0-9._-]+")
PAGE_RANGE_RE = re.compile(r"^(\d+)(?:-(\d+))?$")


def redact(text: object, api_key: str = "") -> str:
    value = str(text)
    if api_key:
        value = value.replace(api_key, "[REDACTED]")
    value = re.sub(
        r"(?i)(ServiceKey|accessKey|KIPRIS_API_KEY)=([^&\s]+)",
        r"\1=[REDACTED]",
        value,
    )
    return value


def normalize_patent_number(value: str, field: str = "patent number") -> str:
    normalized = re.sub(r"[\s-]", "", value or "")
    if not PATENT_NUMBER_RE.fullmatch(normalized):
        raise ValidationError(f"Invalid {field}. Use a Korean patent number without punctuation.")
    return normalized.upper()


def safe_cache_token(value: str) -> str:
    cleaned = SAFE_TOKEN_RE.sub("_", value).strip("._-")[:80]
    if not cleaned or cleaned in {".", ".."}:
        cleaned = hashlib.sha256(value.encode("utf-8")).hexdigest()
    return cleaned


def safe_join(root: Path, *parts: str) -> Path:
    root_resolved = root.resolve()
    candidate = root_resolved.joinpath(*parts).resolve()
    if candidate != root_resolved and root_resolved not in candidate.parents:
        raise ValidationError("Unsafe cache path rejected.")
    return candidate


def validate_download_url(value: str) -> str:
    parsed = urlsplit((value or "").strip())
    host = (parsed.hostname or "").lower().rstrip(".")
    if parsed.scheme not in {"http", "https"}:
        raise ValidationError("Download URL must use HTTP or HTTPS.")
    if parsed.username or parsed.password or parsed.port not in {None, 80, 443}:
        raise ValidationError("Download URL contains unsafe authority data.")
    if host not in ALLOWED_DOWNLOAD_HOSTS:
        raise ValidationError("Download host is not an approved KIPRIS host.")
    if not parsed.path.startswith("/") or "\\" in parsed.path:
        raise ValidationError("Download URL path is invalid.")
    # Prefer encrypted transport when the official host supports it.
    if parsed.scheme == "http":
        parsed = SplitResult("https", parsed.netloc, parsed.path, parsed.query, "")
    return urlunsplit(parsed)


def parse_page_range(value: str | None, page_count: int) -> tuple[int, int] | None:
    if value is None or not value.strip():
        return None
    match = PAGE_RANGE_RE.fullmatch(value.strip())
    if not match:
        raise ValidationError("pages must be a 1-based range such as '10-20'.")
    start = int(match.group(1))
    end = int(match.group(2) or start)
    if start < 1 or end < start or end > page_count:
        raise ValidationError(f"pages must be within 1-{page_count}.")
    return start, end
