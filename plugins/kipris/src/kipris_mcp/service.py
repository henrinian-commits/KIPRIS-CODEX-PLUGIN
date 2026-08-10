"""Cache-aware use cases exposed by the MCP tools."""

from __future__ import annotations

import mimetypes
from typing import Any

from .cache import DiskCache
from .client import KiprisClient
from .config import Settings
from .documents import DocumentStore
from .errors import ApiError, ValidationError
from .security import normalize_patent_number
from .stats import UsageStats


def _compact(value: str | None) -> str | None:
    return " ".join(value.split()) if value and value.strip() else None


class KiprisService:
    def __init__(
        self,
        settings: Settings | None = None,
        *,
        transport=None,
        document_transport=None,
    ):
        self.settings = settings or Settings.from_env()
        self.cache = DiskCache(self.settings.cache_dir)
        self.stats = UsageStats(self.cache)
        self.client = KiprisClient(self.settings, self.stats, transport=transport)
        self.documents = DocumentStore(self.settings, self.cache, transport=document_transport)

    async def aclose(self) -> None:
        await self.client.aclose()
        await self.documents.aclose()

    async def search_patents(self, **criteria: Any) -> dict[str, Any]:
        self.stats.tool("search_patents")
        page = max(1, int(criteria.pop("page", 1)))
        page_size = max(1, min(100, int(criteria.pop("page_size", 20))))
        criteria = {
            key: _compact(value) if isinstance(value, str) else value
            for key, value in criteria.items()
        }
        criteria = {key: value for key, value in criteria.items() if value not in {None, ""}}
        date_field = criteria.pop("date_field", "application")
        if criteria.get("date_from") or criteria.get("date_to"):
            criteria["date_field"] = date_field
        if not criteria:
            raise ValidationError("Provide at least one patent search criterion.")

        cache_payload = {"criteria": criteria, "page": page, "page_size": page_size}
        cache_key = self.cache.key(cache_payload)
        cached = self.cache.get_json("search", cache_key, self.settings.search_ttl_seconds)
        if cached is not None:
            self.stats.cache_event(True)
            return {**cached, "cache_hit": True, "source": "KIPRIS API cached response"}
        self.stats.cache_event(False)

        cpc = criteria.pop("cpc", None)
        if cpc:
            if criteria:
                raise ValidationError(
                    "The official CPC operation cannot combine CPC with other fields. "
                    "Run CPC first, then refine locally."
                )
            operation = "cpcSearchInfo"
            params = {
                "cpcNumber": cpc,
                "patent": "true",
                "utility": "true",
                "docsStart": page,
                "docsCount": page_size,
                "descSort": "true",
                "sortSpec": "AD",
            }
        else:
            operation = "getAdvancedSearch"
            params = self._advanced_params(criteria, page, page_size)

        root = await self.client.request(operation, params, "search")
        result = self.client.parse_search(root)
        result.update(
            {
                "page_size": len(result["patents"]),
                "has_more": page * page_size < result["total_count"],
                "next_page": page + 1 if page * page_size < result["total_count"] else None,
                "cache_hit": False,
                "source": "KIPRIS Plus official REST API",
            }
        )
        self.cache.put_json("search", cache_key, result)
        return result

    @staticmethod
    def _advanced_params(criteria: dict[str, Any], page: int, page_size: int) -> dict[str, Any]:
        mapping = {
            "keyword": "word",
            "applicant": "applicant",
            "inventor": "inventors",
            "application_number": "applicationNumber",
            "publication_number": "openNumber",
            "announcement_number": "publicationNumber",
            "registration_number": "registerNumber",
            "ipc": "ipcNumber",
        }
        params = {mapping[key]: value for key, value in criteria.items() if key in mapping}
        date_from = criteria.get("date_from")
        date_to = criteria.get("date_to")
        if date_from or date_to:
            if not (date_from and date_to):
                raise ValidationError("date_from and date_to must be provided together.")
            start = str(date_from).replace("-", "")
            end = str(date_to).replace("-", "")
            if not (start.isdigit() and end.isdigit() and len(start) == len(end) == 8):
                raise ValidationError("Dates must use YYYY-MM-DD or YYYYMMDD.")
            if start != end:
                raise ValidationError(
                    "The official KIPRIS operation documents a single exact date, not a "
                    "date-range syntax. Use the same date for date_from and date_to."
                )
            field = criteria.get("date_field", "application")
            date_mapping = {
                "application": "applicationDate",
                "publication": "openDate",
                "announcement": "publicationDate",
                "registration": "registerDate",
            }
            if field not in date_mapping:
                raise ValidationError("date_field is invalid.")
            params[date_mapping[field]] = start
        params.update(
            {
                "patent": "true",
                "utility": "true",
                "lastvalue": "",
                "pageNo": page,
                "numOfRows": page_size,
                "sortSpec": "AD",
                "descSort": "true",
            }
        )
        return params

    async def get_patent(
        self,
        application_number: str | None,
        publication_number: str | None,
        registration_number: str | None,
    ) -> dict[str, Any]:
        self.stats.tool("get_patent")
        supplied = {
            key: value
            for key, value in {
                "application_number": application_number,
                "publication_number": publication_number,
                "registration_number": registration_number,
            }.items()
            if value
        }
        if len(supplied) != 1:
            raise ValidationError("Provide exactly one patent identifier.")
        field, raw = next(iter(supplied.items()))
        number = normalize_patent_number(raw, field.replace("_", " "))
        key = self.cache.key({field: number})
        cached = self.cache.get_json("detail", key, self.settings.detail_ttl_seconds)
        if cached is not None:
            self.stats.cache_event(True)
            return {**cached, "cache_hit": True}
        self.stats.cache_event(False)
        params = self._advanced_params({field: number}, page=1, page_size=5)
        root = await self.client.request("getAdvancedSearch", params, "detail")
        result = self.client.parse_search(root)
        exact = next(
            (
                patent
                for patent in result["patents"]
                if (patent.get(field) or "").replace("-", "") == number
            ),
            result["patents"][0] if result["patents"] else None,
        )
        if exact is None:
            raise ApiError(f"No KIPRIS patent matched {field}.")
        output = {
            **exact,
            "identifier_used": {field: number},
            "source": "KIPRIS Plus official REST API",
            "cache_hit": False,
        }
        self.cache.put_json("detail", key, output)
        return output

    async def get_representative_drawing(self, application_number: str) -> dict[str, Any]:
        self.stats.tool("get_representative_drawing")
        number = normalize_patent_number(application_number, "application number")
        key = self.cache.key({"application_number": number})
        cached = self.cache.get_json("drawing", key, self.settings.drawing_ttl_seconds)
        if cached is not None:
            self.stats.cache_event(True)
            return {**cached, "cache_hit": True}
        self.stats.cache_event(False)
        root = await self.client.request(
            "getReprsntFloorPlanInfoSearch",
            {"applicationNumber": number},
            "drawing_lookup",
        )
        lookup = self.client.parse_file_lookup(root)
        if not lookup:
            raise ApiError("KIPRIS did not return a representative drawing path.")
        suffix = mimetypes.guess_extension(mimetypes.guess_type(lookup["url"])[0] or "") or ".img"
        saved = await self.documents.download(
            lookup["url"], "drawing_files", number, suffix, expect_pdf=False
        )
        result = {
            "application_number": number,
            "file_name": lookup["file_name"],
            "official_url": saved["url"],
            "local_path": saved["path"],
            "size_bytes": saved["size_bytes"],
            "cache_hit": saved["cache_hit"],
            "source": "KIPRIS Plus representative drawing operation",
        }
        self.cache.put_json("drawing", key, result)
        return result

    async def read_fulltext(
        self,
        application_number: str,
        section: str,
        pages: str | None,
        document_type: str,
        chunk: int,
        chunk_chars: int,
    ) -> dict[str, Any]:
        self.stats.tool("read_fulltext")
        number = normalize_patent_number(application_number, "application number")
        if section not in {
            "abstract",
            "claims",
            "independent_claims",
            "description",
            "embodiments",
            "drawings",
            "full",
        }:
            raise ValidationError("Unsupported full-text section.")
        if document_type not in {"auto", "publication", "announcement"}:
            raise ValidationError("document_type must be auto, publication, or announcement.")

        metadata_key = self.cache.key({"application_number": number, "type": document_type})
        metadata = self.cache.get_json("fulltext", metadata_key, ttl_seconds=None)
        if metadata is None or not metadata.get("local_path"):
            metadata = await self._fetch_fulltext(number, document_type)
            self.cache.put_json("fulltext", metadata_key, metadata)
        else:
            self.stats.cache_event(True)
        extracted = self.documents.extract_pdf(
            metadata["local_path"],
            section=section,
            pages=pages,
            chunk=chunk,
            chunk_chars=chunk_chars,
        )
        return {**metadata, **extracted, "source": "KIPRIS Plus full-text PDF"}

    async def _fetch_fulltext(self, number: str, document_type: str) -> dict[str, Any]:
        candidates = {
            "publication": [("getPubFullTextInfoSearch", "publication")],
            "announcement": [("getAnnFullTextInfoSearch", "announcement")],
            "auto": [
                ("getAnnFullTextInfoSearch", "announcement"),
                ("getPubFullTextInfoSearch", "publication"),
            ],
        }[document_type]
        self.stats.cache_event(False)
        for operation, kind in candidates:
            root = await self.client.request(
                operation, {"applicationNumber": number}, "fulltext_lookup"
            )
            lookup = self.client.parse_file_lookup(root)
            if not lookup:
                continue
            saved = await self.documents.download(
                lookup["url"], "pdf", f"{number}-{kind}", ".pdf", expect_pdf=True
            )
            return {
                "application_number": number,
                "document_type": kind,
                "file_name": lookup["file_name"],
                "official_url": saved["url"],
                "local_path": saved["path"],
                "download_cache_hit": saved["cache_hit"],
            }
        raise ApiError("KIPRIS did not return an available publication or announcement PDF.")

    def get_usage_stats(self) -> dict[str, Any]:
        self.stats.tool("get_usage_stats")
        return self.stats.snapshot()
