"""Cache-aware use cases exposed by the MCP tools."""

from __future__ import annotations

import mimetypes
import re
import unicodedata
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


def _number_key(value: str | None) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", value or "")


def _normalized_term(value: str) -> str:
    return unicodedata.normalize("NFKC", " ".join(value.split())).casefold()


def _evidence_snippet(text: str, term: str, width: int = 220) -> str:
    folded = text.casefold()
    index = folded.find(term.casefold())
    if index < 0:
        return text[:width]
    start = max(0, index - width // 3)
    end = min(len(text), start + width)
    return text[start:end]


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
        right_type = str(criteria.pop("right_type", "patent"))
        sort_field = str(criteria.pop("sort_field", "application"))
        sort_order = str(criteria.pop("sort_order", "desc"))
        exact_terms = criteria.pop("exact_terms", None)
        exact_match_fields = str(criteria.pop("exact_match_fields", "title_or_abstract"))
        exact_match_mode = str(criteria.pop("exact_match_mode", "any"))
        if right_type not in {"patent", "utility", "all"}:
            raise ValidationError("right_type must be patent, utility, or all.")
        if sort_field not in {"application", "publication", "announcement", "registration"}:
            raise ValidationError(
                "sort_field must be application, publication, announcement, or registration."
            )
        if sort_order not in {"asc", "desc"}:
            raise ValidationError("sort_order must be asc or desc.")
        if exact_match_fields not in {"title", "abstract", "title_or_abstract"}:
            raise ValidationError(
                "exact_match_fields must be title, abstract, or title_or_abstract."
            )
        if exact_match_mode not in {"any", "all"}:
            raise ValidationError("exact_match_mode must be any or all.")
        if exact_terms is not None and not isinstance(exact_terms, list):
            raise ValidationError("exact_terms must be a list of literal terms.")
        exact_terms = [
            compact for term in (exact_terms or []) if (compact := _compact(str(term))) is not None
        ]
        if len(exact_terms) > 20:
            raise ValidationError("exact_terms accepts at most 20 terms.")
        if any(len(term) > 200 for term in exact_terms):
            raise ValidationError("Each exact term must be 200 characters or fewer.")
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
        query_criteria = dict(criteria)

        cache_payload = {
            "criteria": criteria,
            "page": page,
            "page_size": page_size,
            "right_type": right_type,
            "sort_field": sort_field,
            "sort_order": sort_order,
        }
        cache_key = self.cache.key(cache_payload)
        cached = self.cache.get_json("search", cache_key, self.settings.search_ttl_seconds)
        if cached is not None:
            self.stats.cache_event(True)
            base_result = {
                **cached,
                "cache_hit": True,
                "source": "KIPRIS API cached response",
            }
        else:
            self.stats.cache_event(False)
            cpc = criteria.pop("cpc", None)
            if cpc:
                if criteria:
                    raise ValidationError(
                        "The official CPC operation cannot combine CPC with other fields. "
                        "Run CPC first, then refine locally."
                    )
                operation = "cpcSearchInfo"
                params = self._search_controls(right_type, sort_field, sort_order, page, page_size)
                params.pop("pageNo", None)
                params.pop("numOfRows", None)
                params.update({"cpcNumber": cpc, "docsStart": page, "docsCount": page_size})
            else:
                operation = "getAdvancedSearch"
                params = self._advanced_params(
                    criteria,
                    page,
                    page_size,
                    right_type=right_type,
                    sort_field=sort_field,
                    sort_order=sort_order,
                )

            root = await self.client.request(operation, params, "search")
            result = self.client.parse_search(root)
            api_page_size = len(result["patents"])
            result.update(
                {
                    "requested_page_size": page_size,
                    "api_page_size": api_page_size,
                    "has_more": page * page_size < result["total_count"],
                    "next_page": (page + 1 if page * page_size < result["total_count"] else None),
                    "cache_hit": False,
                    "source": "KIPRIS Plus official REST API",
                    "query_criteria": query_criteria,
                }
            )
            self.cache.put_json("search", cache_key, result)
            base_result = result

        return self._apply_exact_filter(
            base_result,
            exact_terms=exact_terms,
            fields=exact_match_fields,
            mode=exact_match_mode,
            right_type=right_type,
            sort_field=sort_field,
            sort_order=sort_order,
        )

    @staticmethod
    def _search_controls(
        right_type: str,
        sort_field: str,
        sort_order: str,
        page: int,
        page_size: int,
    ) -> dict[str, Any]:
        rights = {
            "patent": ("true", "false"),
            "utility": ("false", "true"),
            "all": ("true", "true"),
        }
        sort_specs = {
            "application": "AD",
            "publication": "OPD",
            "announcement": "PD",
            "registration": "GD",
        }
        patent, utility = rights[right_type]
        return {
            "patent": patent,
            "utility": utility,
            "lastvalue": "",
            "pageNo": page,
            "numOfRows": page_size,
            "sortSpec": sort_specs[sort_field],
            "descSort": "true" if sort_order == "desc" else "false",
        }

    @classmethod
    def _apply_exact_filter(
        cls,
        result: dict[str, Any],
        *,
        exact_terms: list[str],
        fields: str,
        mode: str,
        right_type: str,
        sort_field: str,
        sort_order: str,
    ) -> dict[str, Any]:
        source_patents = result.get("patents", [])
        field_names = {
            "title": ("title",),
            "abstract": ("abstract",),
            "title_or_abstract": ("title", "abstract"),
        }[fields]
        filtered: list[dict[str, Any]] = []
        normalized_terms = [(term, _normalized_term(term)) for term in exact_terms]
        for patent in source_patents:
            evidence: list[dict[str, str]] = []
            matched_terms: list[str] = []
            for original_term, normalized_term in normalized_terms:
                term_matched = False
                for field in field_names:
                    text = patent.get(field) or ""
                    if normalized_term in _normalized_term(text):
                        term_matched = True
                        evidence.append(
                            {
                                "term": original_term,
                                "field": field,
                                "snippet": _evidence_snippet(text, original_term),
                                "match_type": (
                                    "literal_case_insensitive"
                                    if original_term.casefold() in text.casefold()
                                    else "nfkc_casefold"
                                ),
                            }
                        )
                if term_matched:
                    matched_terms.append(original_term)
            keep = not exact_terms or (
                len(matched_terms) == len(exact_terms) if mode == "all" else bool(matched_terms)
            )
            if keep:
                item = dict(patent)
                if exact_terms:
                    item["matched_terms"] = matched_terms
                    item["match_evidence"] = evidence
                filtered.append(item)

        dates = [
            digits
            for patent in source_patents
            if (digits := re.sub(r"\D", "", patent.get("application_date") or ""))
        ]
        output = dict(result)
        output["patents"] = filtered
        output["page_size"] = len(filtered)
        output["returned_count"] = len(filtered)
        output["search_parameters"] = {
            "criteria": result.get("query_criteria", {}),
            "right_type": right_type,
            "sort_field": sort_field,
            "sort_order": sort_order,
        }
        output["review_scope"] = {
            "screened_count": len(source_patents),
            "returned_count": len(filtered),
            "api_total_count": result.get("total_count", 0),
            "screened_application_date_from": min(dates) if dates else None,
            "screened_application_date_to": max(dates) if dates else None,
            "page": result.get("page", 1),
            "has_more_api_results": bool(result.get("has_more")),
            "next_page": result.get("next_page"),
            "scope_note": (
                "Only the returned API page was screened; api_total_count was not fully reviewed."
            ),
        }
        output["exact_filter"] = {
            "applied": bool(exact_terms),
            "terms": exact_terms,
            "fields": fields,
            "mode": mode,
            "matched_count": len(filtered) if exact_terms else None,
        }
        return output

    @classmethod
    def _advanced_params(
        cls,
        criteria: dict[str, Any],
        page: int,
        page_size: int,
        *,
        right_type: str = "all",
        sort_field: str = "application",
        sort_order: str = "desc",
    ) -> dict[str, Any]:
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
        params.update(cls._search_controls(right_type, sort_field, sort_order, page, page_size))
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
        request_key = self.cache.key({"detail_schema": 2, field: number})
        cached = self.cache.get_json("detail", request_key, self.settings.detail_ttl_seconds)
        if cached is not None:
            self.stats.cache_event(True)
            return {**cached, "cache_hit": True}
        self.stats.cache_event(False)
        if field == "application_number":
            application_number = number
        else:
            params = self._advanced_params(
                {field: number},
                page=1,
                page_size=5,
                right_type="all",
            )
            search_root = await self.client.request("getAdvancedSearch", params, "detail")
            search_result = self.client.parse_search(search_root)
            exact = next(
                (
                    patent
                    for patent in search_result["patents"]
                    if _number_key(patent.get(field)) == _number_key(number)
                ),
                None,
            )
            if exact is None or not exact.get("application_number"):
                raise ApiError(f"No exact KIPRIS patent matched {field}.")
            application_number = normalize_patent_number(
                exact["application_number"], "application number"
            )

        detail_root = await self.client.request(
            "getBibliographyDetailInfoSearch",
            {"applicationNumber": application_number},
            "detail",
        )
        detail = self.client.parse_bibliography_detail(detail_root)
        if _number_key(detail.get("application_number")) != _number_key(application_number):
            raise ApiError("KIPRIS bibliography detail returned a different application number.")
        output = {
            **detail,
            "identifier_used": {field: number},
            "source": "KIPRIS Plus official bibliography-detail REST API",
            "cache_hit": False,
        }
        self.cache.put_json("detail", request_key, output)
        application_key = self.cache.key(
            {"detail_schema": 2, "application_number": application_number}
        )
        if application_key != request_key:
            self.cache.put_json("detail", application_key, output)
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
