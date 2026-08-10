"""Bounded, entity-safe XML parsing for KIPRIS responses."""

from __future__ import annotations

from collections.abc import Iterable

from defusedxml import ElementTree as DefusedET

from .errors import ApiError


def parse_xml(data: bytes, max_bytes: int):
    if len(data) > max_bytes:
        raise ApiError(f"KIPRIS XML response exceeded {max_bytes} bytes.")
    try:
        return DefusedET.fromstring(data)
    except Exception as exc:
        raise ApiError("KIPRIS returned malformed or unsafe XML.") from exc


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def children_named(element, *names: str) -> Iterable:
    wanted = {name.lower() for name in names}
    for child in element.iter():
        if local_name(child.tag).lower() in wanted:
            yield child


def first_text(element, *names: str) -> str | None:
    for child in children_named(element, *names):
        if child.text and child.text.strip():
            return child.text.strip()
    return None


def direct_text(element, *names: str) -> str | None:
    wanted = {name.lower() for name in names}
    for child in list(element):
        if local_name(child.tag).lower() in wanted and child.text and child.text.strip():
            return child.text.strip()
    return None


def result_error(root) -> tuple[str | None, str | None]:
    code = first_text(root, "resultCode", "ResultCode")
    message = first_text(root, "resultMsg", "ResultMsg", "errorMsg", "ErrorMessage")
    if code and code not in {"00", "0", "SUCCESS"}:
        return code, message or "KIPRIS API error"
    return None, None
