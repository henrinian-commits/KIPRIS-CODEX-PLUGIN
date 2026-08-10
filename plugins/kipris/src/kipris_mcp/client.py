"""Official KIPRIS Plus REST client with bounded retries and response parsing."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from .config import Settings
from .errors import ApiError, ConfigurationError
from .security import redact
from .stats import UsageStats
from .xmlutil import direct_text, first_text, local_name, parse_xml, result_error

SERVICE = "patUtiModInfoSearchSevice"  # Official endpoint spelling.


class KiprisClient:
    def __init__(
        self,
        settings: Settings,
        stats: UsageStats,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.settings = settings
        self.stats = stats
        timeout = httpx.Timeout(
            connect=settings.connect_timeout_seconds,
            read=settings.read_timeout_seconds,
            write=settings.read_timeout_seconds,
            pool=settings.connect_timeout_seconds,
        )
        self.http = httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=False,
            transport=transport,
            headers={"User-Agent": "kipris-local-mcp/0.1"},
        )
        self._rate_lock = asyncio.Lock()
        self._last_request_at = 0.0

    async def aclose(self) -> None:
        await self.http.aclose()

    def _require_key(self) -> None:
        if not self.settings.api_key:
            raise ConfigurationError(
                "KIPRIS_API_KEY is not set. Add your REST AccessKey to the local environment."
            )

    async def _throttle(self) -> None:
        """Keep one local process comfortably below KIPRIS's 50 calls/second ceiling."""
        async with self._rate_lock:
            now = asyncio.get_running_loop().time()
            wait_for = 0.05 - (now - self._last_request_at)
            if wait_for > 0:
                await asyncio.sleep(wait_for)
            self._last_request_at = asyncio.get_running_loop().time()

    async def request(self, operation: str, params: dict[str, Any], category: str):
        self._require_key()
        clean_params = {
            key: str(value)
            for key, value in params.items()
            if value is not None and str(value).strip() != ""
        }
        clean_params["ServiceKey"] = self.settings.api_key
        url = f"{self.settings.base_url}/{SERVICE}/{operation}"
        last_error: Exception | None = None

        for attempt in range(self.settings.max_retries):
            await self._throttle()
            self.stats.api(category)
            try:
                async with self.http.stream("GET", url, params=clean_params) as response:
                    if (
                        response.status_code in {408, 429} or response.status_code >= 500
                    ) and attempt + 1 < self.settings.max_retries:
                        await asyncio.sleep(0.5 * (2**attempt))
                        continue
                    if 400 <= response.status_code < 500:
                        raise ApiError(f"KIPRIS request rejected with HTTP {response.status_code}.")
                    response.raise_for_status()
                    chunks: list[bytes] = []
                    size = 0
                    async for chunk in response.aiter_bytes():
                        size += len(chunk)
                        if size > self.settings.max_xml_bytes:
                            raise ApiError("KIPRIS XML response is too large.")
                        chunks.append(chunk)
                root = parse_xml(b"".join(chunks), self.settings.max_xml_bytes)
                code, message = result_error(root)
                if code:
                    raise ApiError(f"KIPRIS API error {code}: {message}")
                return root
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = exc
                if attempt + 1 < self.settings.max_retries:
                    await asyncio.sleep(0.5 * (2**attempt))
                    continue
            except httpx.HTTPStatusError as exc:
                last_error = exc
                if attempt + 1 < self.settings.max_retries and exc.response.status_code >= 500:
                    await asyncio.sleep(0.5 * (2**attempt))
                    continue
                break
            except ApiError:
                raise

        message = redact(last_error or "unknown network failure", self.settings.api_key)
        raise ApiError(f"KIPRIS network request failed after bounded retries: {message}")

    @staticmethod
    def parse_search(root) -> dict[str, Any]:
        patents: list[dict[str, Any]] = []
        for element in root.iter():
            name = local_name(element.tag).lower()
            if name not in {"item", "patentutilityinfo"}:
                continue
            application_number = direct_text(element, "applicationNumber", "ApplicationNumber")
            title = direct_text(element, "inventionTitle", "InventionName")
            if not application_number and not title:
                continue
            patents.append(
                {
                    "title": title,
                    "application_number": application_number,
                    "publication_number": direct_text(element, "openNumber", "OpeningNumber"),
                    "announcement_number": direct_text(
                        element, "publicationNumber", "PublicNumber"
                    ),
                    "registration_number": direct_text(
                        element, "registerNumber", "RegistrationNumber"
                    ),
                    "application_date": direct_text(element, "applicationDate", "ApplicationDate"),
                    "publication_date": direct_text(element, "openDate", "OpeningDate"),
                    "announcement_date": direct_text(element, "publicationDate", "PublicDate"),
                    "registration_date": direct_text(element, "registerDate", "RegistrationDate"),
                    "applicant": direct_text(element, "applicantName", "Applicant"),
                    "inventor": direct_text(element, "inventorName", "Inventor"),
                    "ipc": direct_text(
                        element, "ipcNumber", "InternationalpatentclassificationNumber"
                    ),
                    "cpc": direct_text(element, "cpcNumber", "CpcNumber"),
                    "status": direct_text(element, "registerStatus", "RegistrationStatus"),
                    "abstract": direct_text(element, "astrtCont", "Abstract"),
                    "drawing_url": direct_text(
                        element, "bigDrawing", "DrawingPath", "drawing", "ThumbnailPath"
                    ),
                }
            )

        total_raw = first_text(root, "totalCount", "TotalSearchCount") or str(len(patents))
        page_raw = first_text(root, "pageNo", "SearchStartNumber") or "1"
        try:
            total = int(total_raw)
        except ValueError:
            total = len(patents)
        try:
            page = int(page_raw)
        except ValueError:
            page = 1
        return {"patents": patents, "total_count": total, "page": page}

    @staticmethod
    def parse_file_lookup(root) -> dict[str, str] | None:
        path = first_text(root, "largePath", "path", "Path")
        if not path:
            return None
        return {
            "file_name": first_text(root, "docName", "DocName") or "",
            "url": path,
        }
