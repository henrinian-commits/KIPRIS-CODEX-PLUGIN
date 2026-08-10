"""Five-tool local STDIO MCP server for explicit KIPRIS research."""

from __future__ import annotations

import asyncio
import atexit
import warnings
from contextlib import suppress
from typing import Literal

from .errors import KiprisError
from .security import redact
from .service import KiprisService

warnings.filterwarnings(
    "ignore",
    message="Field 'lifespan' has an incomplete definition.*",
)

from mcp.server.fastmcp import FastMCP  # noqa: E402

SERVER_INSTRUCTIONS = """KIPRIS tools are for explicitly initiated KIPRIS patent research only.
Do not proactively use them for unrelated conversation. Start ordinary searches with
search_patents. Use get_patent only after a result needs detail, representative drawing only on
request, and read_fulltext only when the user explicitly asks to read or analyze a full text,
gazette, claims, description, embodiments, drawings, or specified pages. Reuse cached results and
avoid redundant API calls because free accounts have a combined monthly call limit."""

mcp = FastMCP("KIPRIS", instructions=SERVER_INSTRUCTIONS)
_service: KiprisService | None = None


def service() -> KiprisService:
    global _service
    if _service is None:
        _service = KiprisService()
    return _service


def _safe_call_error(exc: Exception) -> dict[str, str]:
    api_key = service().settings.api_key
    if isinstance(exc, KiprisError):
        message = redact(exc, api_key)
    else:
        message = "Unexpected local KIPRIS MCP error. No secret was included."
    return {"error": message}


@mcp.tool(name="search_patents")
async def search_patents(
    keyword: str | None = None,
    applicant: str | None = None,
    inventor: str | None = None,
    application_number: str | None = None,
    publication_number: str | None = None,
    announcement_number: str | None = None,
    registration_number: str | None = None,
    ipc: str | None = None,
    cpc: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    date_field: Literal[
        "application", "publication", "announcement", "registration"
    ] = "application",
    right_type: Literal["patent", "utility", "all"] = "patent",
    sort_field: Literal[
        "application", "publication", "announcement", "registration"
    ] = "application",
    sort_order: Literal["asc", "desc"] = "desc",
    exact_terms: list[str] | None = None,
    exact_match_fields: Literal["title", "abstract", "title_or_abstract"] = ("title_or_abstract"),
    exact_match_mode: Literal["any", "all"] = "any",
    page: int = 1,
    page_size: int = 20,
) -> dict:
    """Search Korean patents and utility models through the official KIPRIS Plus REST API.

    Use only in an explicitly initiated KIPRIS patent workflow. This search never downloads a
    full-text PDF. Use exact_terms for deterministic literal matching within the title and/or
    abstract of this API page; it does not search claims or later pages. The response reports the
    screened count, date range, and whether more API pages exist. CPC is supported by the official
    CPC operation and cannot be combined with other criteria in a single request. The official date
    operation documents an exact date only; use the same value for date_from/date_to.
    publication_number means 공개번호; announcement_number means 공고번호.
    """
    try:
        return await service().search_patents(
            keyword=keyword,
            applicant=applicant,
            inventor=inventor,
            application_number=application_number,
            publication_number=publication_number,
            announcement_number=announcement_number,
            registration_number=registration_number,
            ipc=ipc,
            cpc=cpc,
            date_from=date_from,
            date_to=date_to,
            date_field=date_field,
            right_type=right_type,
            sort_field=sort_field,
            sort_order=sort_order,
            exact_terms=exact_terms,
            exact_match_fields=exact_match_fields,
            exact_match_mode=exact_match_mode,
            page=page,
            page_size=page_size,
        )
    except Exception as exc:
        return _safe_call_error(exc)


@mcp.tool(name="get_patent")
async def get_patent(
    application_number: str | None = None,
    publication_number: str | None = None,
    registration_number: str | None = None,
) -> dict:
    """Get one patent's official bibliography details without downloading its full-text PDF.

    Supply exactly one identifier. Use this after the user selects a search result or directly
    supplies a Korean application, publication (공개), or registration number. Identifier matching
    is exact; a nearby search result is never substituted. Claim text returned incidentally by the
    official bibliography endpoint is intentionally omitted from this ordinary detail response.
    """
    try:
        return await service().get_patent(
            application_number, publication_number, registration_number
        )
    except Exception as exc:
        return _safe_call_error(exc)


@mcp.tool(name="get_representative_drawing")
async def get_representative_drawing(application_number: str) -> dict:
    """Fetch and cache the official representative drawing only when the user asks to see it.

    Returns the validated official URL and a local cached file path. It does not read or download
    the complete patent PDF.
    """
    try:
        return await service().get_representative_drawing(application_number)
    except Exception as exc:
        return _safe_call_error(exc)


@mcp.tool(name="read_fulltext")
async def read_fulltext(
    application_number: str,
    section: Literal[
        "abstract",
        "claims",
        "independent_claims",
        "description",
        "embodiments",
        "drawings",
        "full",
    ] = "claims",
    pages: str | None = None,
    document_type: Literal["auto", "publication", "announcement"] = "auto",
    chunk: int = 1,
    chunk_chars: int = 20_000,
) -> dict:
    """Download/cache a KIPRIS full-text PDF and extract bounded text.

    IMPORTANT: call this only when the user explicitly asks to read the full text or gazette,
    analyze claims, inspect the description/embodiments/drawings, or search specified PDF pages.
    Ordinary patent search and detail requests must not call this tool. Use pages like "10-20";
    large output is chunked and the response provides next_chunk.
    """
    try:
        return await service().read_fulltext(
            application_number,
            section,
            pages,
            document_type,
            chunk,
            chunk_chars,
        )
    except Exception as exc:
        return _safe_call_error(exc)


@mcp.tool(name="get_usage_stats")
def get_usage_stats() -> dict:
    """Show local estimated API calls, cache hits/misses, cached PDFs, and cache location.

    KIPRIS does not expose account-level remaining quota through this implementation, so the
    result is explicitly labeled as a local estimate.
    """
    try:
        return service().get_usage_stats()
    except Exception as exc:
        return _safe_call_error(exc)


def _close_service() -> None:
    if _service is None:
        return
    with suppress(Exception):
        asyncio.run(_service.aclose())


atexit.register(_close_service)


def main() -> None:
    """Run only the local STDIO transport; stdout remains reserved for MCP frames."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
