from __future__ import annotations

from pathlib import Path

import pytest

from kipris_mcp.errors import ValidationError
from kipris_mcp.security import (
    normalize_patent_number,
    parse_page_range,
    redact,
    safe_join,
    validate_download_url,
)


def test_api_key_redaction() -> None:
    key = "very-secret"
    text = f"failed ServiceKey={key}&x=1 KIPRIS_API_KEY={key}"
    redacted = redact(text, key)
    assert key not in redacted
    assert redacted.count("[REDACTED]") >= 2


def test_safe_kipris_download_url_and_https_upgrade() -> None:
    result = validate_download_url("http://file.kipris.or.kr/patent/a.pdf")
    assert result == "https://file.kipris.or.kr/patent/a.pdf"


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example/a.pdf",
        "file:///etc/passwd",
        "https://plus.kipris.or.kr.evil.example/a.pdf",
        "https://user:pass@plus.kipris.or.kr/a.pdf",
        "https://plus.kipris.or.kr:444/a.pdf",
    ],
)
def test_unsafe_download_url_rejected(url: str) -> None:
    with pytest.raises(ValidationError):
        validate_download_url(url)


def test_path_traversal_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        safe_join(tmp_path, "..", "outside")


def test_patent_number_and_page_range_validation() -> None:
    assert normalize_patent_number("10-2024-0001234") == "1020240001234"
    assert parse_page_range("10-20", 30) == (10, 20)
    with pytest.raises(ValidationError):
        normalize_patent_number("../../secret")
    with pytest.raises(ValidationError):
        parse_page_range("0-100", 20)
