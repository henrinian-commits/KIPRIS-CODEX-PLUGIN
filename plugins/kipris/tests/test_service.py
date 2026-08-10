from __future__ import annotations

from io import BytesIO

import httpx
import pytest
from pypdf import PdfWriter

from kipris_mcp.errors import ApiError, DownloadError, ValidationError
from kipris_mcp.service import KiprisService


@pytest.mark.asyncio
async def test_search_cache_and_no_fulltext_call(settings, search_xml) -> None:
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        return httpx.Response(200, content=search_xml)

    service = KiprisService(settings, transport=httpx.MockTransport(handler))
    first = await service.search_patents(keyword="HBM", page=1, page_size=20)
    second = await service.search_patents(keyword="HBM", page=1, page_size=20)
    await service.aclose()
    assert first["cache_hit"] is False
    assert second["cache_hit"] is True
    assert len(paths) == 1
    assert all("FullText" not in path for path in paths)


@pytest.mark.asyncio
async def test_search_rights_sort_and_exact_filter_share_api_cache(settings, search_xml) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=search_xml)

    service = KiprisService(settings, transport=httpx.MockTransport(handler))
    matched = await service.search_patents(
        applicant="Samsung",
        right_type="patent",
        sort_field="publication",
        sort_order="asc",
        exact_terms=["HBM", "stacked memory"],
        exact_match_fields="title_or_abstract",
        exact_match_mode="all",
        page=1,
        page_size=100,
    )
    unmatched = await service.search_patents(
        applicant="Samsung",
        right_type="patent",
        sort_field="publication",
        sort_order="asc",
        exact_terms=["not present"],
        page=1,
        page_size=100,
    )
    await service.aclose()

    query = seen[0].url.params
    assert query["patent"] == "true"
    assert query["utility"] == "false"
    assert query["sortSpec"] == "OPD"
    assert query["descSort"] == "false"
    assert len(seen) == 1
    assert matched["returned_count"] == 1
    assert matched["review_scope"]["screened_count"] == 1
    assert matched["review_scope"]["api_total_count"] == 1
    assert matched["patents"][0]["matched_terms"] == ["HBM", "stacked memory"]
    assert unmatched["returned_count"] == 0
    assert unmatched["cache_hit"] is True


@pytest.mark.asyncio
async def test_search_requires_real_criterion(settings) -> None:
    service = KiprisService(settings, transport=httpx.MockTransport(lambda request: None))
    with pytest.raises(ValidationError, match="criterion"):
        await service.search_patents(date_field="application", page=1, page_size=20)
    await service.aclose()


@pytest.mark.asyncio
async def test_cpc_uses_official_cpc_operation(settings, search_xml) -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, content=search_xml)

    service = KiprisService(settings, transport=httpx.MockTransport(handler))
    await service.search_patents(cpc="H10B80/00", page=1, page_size=10)
    await service.aclose()
    assert "cpcSearchInfo" in seen[0]
    assert "cpcNumber=H10B80%2F00" in seen[0]


@pytest.mark.asyncio
async def test_exact_date_allowed_but_unverified_range_rejected(settings, search_xml) -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, content=search_xml)

    service = KiprisService(settings, transport=httpx.MockTransport(handler))
    await service.search_patents(
        date_from="2024-01-01",
        date_to="2024-01-01",
        date_field="application",
        page=1,
        page_size=10,
    )
    assert "applicationDate=20240101" in seen[0]
    with pytest.raises(ValidationError, match="single exact date"):
        await service.search_patents(
            date_from="2024-01-01",
            date_to="2024-01-31",
            date_field="application",
            page=1,
            page_size=10,
        )
    await service.aclose()


@pytest.mark.asyncio
async def test_get_patent_detail_cache_never_calls_fulltext(settings, detail_xml) -> None:
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        return httpx.Response(200, content=detail_xml)

    service = KiprisService(settings, transport=httpx.MockTransport(handler))
    first = await service.get_patent("10-2024-0001234", None, None)
    second = await service.get_patent("1020240001234", None, None)
    await service.aclose()
    assert first["application_number"] == "1020240001234"
    assert second["cache_hit"] is True
    assert len(paths) == 1
    assert "getBibliographyDetailInfoSearch" in paths[0]
    assert all("FullText" not in path for path in paths)


@pytest.mark.asyncio
async def test_get_patent_resolves_secondary_identifier_exactly(
    settings, search_xml, detail_xml
) -> None:
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        if "getAdvancedSearch" in request.url.path:
            return httpx.Response(200, content=search_xml)
        return httpx.Response(200, content=detail_xml)

    service = KiprisService(settings, transport=httpx.MockTransport(handler))
    result = await service.get_patent(None, "10-2025-0012345", None)
    await service.aclose()
    assert result["application_number"] == "1020240001234"
    assert result["identifier_used"] == {"publication_number": "1020250012345"}
    assert len(paths) == 2
    assert "getBibliographyDetailInfoSearch" in paths[1]


@pytest.mark.asyncio
async def test_get_patent_never_substitutes_nearby_search_result(settings, search_xml) -> None:
    service = KiprisService(
        settings,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, content=search_xml)),
    )
    with pytest.raises(ApiError, match="No exact KIPRIS patent matched"):
        await service.get_patent(None, "10-2025-9999999", None)
    await service.aclose()


@pytest.mark.asyncio
async def test_drawing_cache(settings) -> None:
    api_calls = 0
    downloads = 0

    def api_handler(request: httpx.Request) -> httpx.Response:
        nonlocal api_calls
        api_calls += 1
        xml = b"<response><header><resultCode>00</resultCode></header><body><docName>a.jpg</docName><largePath>https://file.kipris.or.kr/a.jpg</largePath></body></response>"
        return httpx.Response(200, content=xml)

    def download_handler(request: httpx.Request) -> httpx.Response:
        nonlocal downloads
        downloads += 1
        return httpx.Response(200, content=b"\xff\xd8\xff\xe0JPEG-DATA")

    service = KiprisService(
        settings,
        transport=httpx.MockTransport(api_handler),
        document_transport=httpx.MockTransport(download_handler),
    )
    first = await service.get_representative_drawing("1020240001234")
    second = await service.get_representative_drawing("1020240001234")
    await service.aclose()
    assert first["local_path"] == second["local_path"]
    assert api_calls == 1
    assert downloads == 1


def _pdf_bytes() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    stream = BytesIO()
    writer.write(stream)
    return stream.getvalue()


@pytest.mark.asyncio
async def test_fulltext_download_starts_only_on_read_fulltext(settings) -> None:
    api_paths: list[str] = []
    download_calls = 0

    def api_handler(request: httpx.Request) -> httpx.Response:
        api_paths.append(request.url.path)
        xml = b"<response><header><resultCode>00</resultCode></header><Item><docName>a.pdf</docName><path>https://file.kipris.or.kr/a.pdf</path></Item></response>"
        return httpx.Response(200, content=xml)

    def download_handler(request: httpx.Request) -> httpx.Response:
        nonlocal download_calls
        download_calls += 1
        return httpx.Response(200, content=_pdf_bytes())

    service = KiprisService(
        settings,
        transport=httpx.MockTransport(api_handler),
        document_transport=httpx.MockTransport(download_handler),
    )
    first = await service.read_fulltext("1020240001234", "claims", None, "auto", 1, 5_000)
    second = await service.read_fulltext("1020240001234", "claims", None, "auto", 1, 5_000)
    await service.aclose()
    assert "getAnnFullTextInfoSearch" in api_paths[0]
    assert download_calls == 1
    assert first["local_path"] == second["local_path"]
    assert first["page_count"] == 1


@pytest.mark.asyncio
async def test_pdf_download_retry_is_bounded(settings) -> None:
    download_calls = 0

    def api_handler(request: httpx.Request) -> httpx.Response:
        xml = b"<response><header><resultCode>00</resultCode></header><Item><docName>a.pdf</docName><path>https://file.kipris.or.kr/a.pdf</path></Item></response>"
        return httpx.Response(200, content=xml)

    def download_handler(request: httpx.Request) -> httpx.Response:
        nonlocal download_calls
        download_calls += 1
        if download_calls < 3:
            return httpx.Response(503, content=b"busy")
        return httpx.Response(200, content=_pdf_bytes())

    service = KiprisService(
        settings,
        transport=httpx.MockTransport(api_handler),
        document_transport=httpx.MockTransport(download_handler),
    )
    result = await service.read_fulltext("1020240001234", "full", None, "announcement", 1, 5_000)
    await service.aclose()
    assert result["page_count"] == 1
    assert download_calls == 3


def test_corrupt_pdf_rejected(settings, tmp_path) -> None:
    service = KiprisService(settings)
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"%PDF-broken")
    with pytest.raises(DownloadError, match="corrupt"):
        service.documents.extract_pdf(
            str(bad), section="full", pages=None, chunk=1, chunk_chars=5_000
        )
