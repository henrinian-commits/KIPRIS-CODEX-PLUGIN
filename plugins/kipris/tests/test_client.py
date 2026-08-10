from __future__ import annotations

import httpx
import pytest

from kipris_mcp.cache import DiskCache
from kipris_mcp.client import KiprisClient
from kipris_mcp.errors import ApiError
from kipris_mcp.stats import UsageStats


@pytest.mark.asyncio
async def test_search_xml_parsing_and_key_transport(settings, search_xml) -> None:
    seen_url = ""

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal seen_url
        seen_url = str(request.url)
        return httpx.Response(200, content=search_xml)

    client = KiprisClient(
        settings, UsageStats(DiskCache(settings.cache_dir)), transport=httpx.MockTransport(handler)
    )
    root = await client.request("getAdvancedSearch", {"word": "HBM"}, "search")
    result = client.parse_search(root)
    await client.aclose()
    assert result["total_count"] == 1
    assert result["patents"][0]["application_number"] == "1020240001234"
    assert "ServiceKey=test-secret-key" in seen_url


def test_bibliography_detail_parsing_omits_claims_and_addresses(detail_xml) -> None:
    from kipris_mcp.xmlutil import parse_xml

    root = parse_xml(detail_xml, 100_000)
    result = KiprisClient.parse_bibliography_detail(root)
    assert result["application_number"] == "1020240001234"
    assert result["publication_number"] == "1020250012345"
    assert result["announcement_number"] == "1020260000456"
    assert result["registration_number"] == "102345678"
    assert result["claim_count"] == 3
    assert result["applicants"][0]["name"] == "Samsung Electronics"
    assert "address" not in result["applicants"][0]
    assert "claim" not in result
    assert "Claim text" not in str(result)


@pytest.mark.asyncio
async def test_empty_result(settings) -> None:
    xml = (
        b"<response><header><resultCode>00</resultCode></header>"
        b"<count><totalCount>0</totalCount></count></response>"
    )
    client = KiprisClient(
        settings,
        UsageStats(DiskCache(settings.cache_dir)),
        transport=httpx.MockTransport(lambda request: httpx.Response(200, content=xml)),
    )
    root = await client.request("getAdvancedSearch", {"word": "none"}, "search")
    assert client.parse_search(root)["patents"] == []
    await client.aclose()


@pytest.mark.asyncio
async def test_malformed_xml(settings) -> None:
    client = KiprisClient(
        settings,
        UsageStats(DiskCache(settings.cache_dir)),
        transport=httpx.MockTransport(lambda request: httpx.Response(200, content=b"<broken")),
    )
    with pytest.raises(ApiError, match="malformed"):
        await client.request("getAdvancedSearch", {"word": "x"}, "search")
    await client.aclose()


@pytest.mark.asyncio
async def test_api_error(settings) -> None:
    xml = (
        b"<response><header><resultCode>30</resultCode>"
        b"<resultMsg>INVALID KEY</resultMsg></header></response>"
    )
    client = KiprisClient(
        settings,
        UsageStats(DiskCache(settings.cache_dir)),
        transport=httpx.MockTransport(lambda request: httpx.Response(200, content=xml)),
    )
    with pytest.raises(ApiError, match="30"):
        await client.request("getAdvancedSearch", {"word": "x"}, "search")
    await client.aclose()


@pytest.mark.asyncio
async def test_retry_then_success(settings, search_xml) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls < 3:
            return httpx.Response(503, content=b"busy")
        return httpx.Response(200, content=search_xml)

    client = KiprisClient(
        settings, UsageStats(DiskCache(settings.cache_dir)), transport=httpx.MockTransport(handler)
    )
    await client.request("getAdvancedSearch", {"word": "x"}, "search")
    await client.aclose()
    assert calls == 3


@pytest.mark.asyncio
async def test_timeout_is_bounded(settings) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("timeout", request=request)

    client = KiprisClient(
        settings, UsageStats(DiskCache(settings.cache_dir)), transport=httpx.MockTransport(handler)
    )
    with pytest.raises(ApiError, match="bounded retries"):
        await client.request("getAdvancedSearch", {"word": "x"}, "search")
    await client.aclose()
    assert calls == settings.max_retries


@pytest.mark.asyncio
async def test_oversized_xml_rejected(settings) -> None:
    payload = b"<x>" + b"a" * settings.max_xml_bytes + b"</x>"
    client = KiprisClient(
        settings,
        UsageStats(DiskCache(settings.cache_dir)),
        transport=httpx.MockTransport(lambda request: httpx.Response(200, content=payload)),
    )
    with pytest.raises(ApiError, match="too large"):
        await client.request("getAdvancedSearch", {"word": "x"}, "search")
    await client.aclose()
