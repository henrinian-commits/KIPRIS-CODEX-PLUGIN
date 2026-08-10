"""Safe KIPRIS document and drawing downloads plus bounded PDF extraction."""

from __future__ import annotations

import asyncio
import os
import tempfile
from contextlib import suppress
from pathlib import Path
from typing import Any

import httpx
from pypdf import PdfReader
from pypdf import filters as pypdf_filters

from .cache import DiskCache
from .config import Settings
from .errors import DownloadError, ValidationError
from .security import parse_page_range, safe_cache_token, validate_download_url

pypdf_filters.ZLIB_MAX_OUTPUT_LENGTH = min(pypdf_filters.ZLIB_MAX_OUTPUT_LENGTH, 25_000_000)


class DocumentStore:
    def __init__(self, settings: Settings, cache: DiskCache, *, transport=None):
        self.settings = settings
        self.cache = cache
        self.http = httpx.AsyncClient(
            timeout=httpx.Timeout(
                connect=settings.connect_timeout_seconds,
                read=settings.read_timeout_seconds,
                write=settings.read_timeout_seconds,
                pool=settings.connect_timeout_seconds,
            ),
            follow_redirects=False,
            transport=transport,
            headers={"User-Agent": "kipris-local-mcp/0.1"},
        )

    async def aclose(self) -> None:
        await self.http.aclose()

    async def download(
        self,
        url: str,
        namespace: str,
        cache_key: str,
        suffix: str,
        *,
        expect_pdf: bool,
    ) -> dict[str, Any]:
        safe_url = validate_download_url(url)
        token = safe_cache_token(cache_key)
        destination = self.cache.file_path(namespace, token, suffix)
        if (
            destination.is_file()
            and destination.stat().st_size > 0
            and (not expect_pdf or destination.read_bytes()[:5] == b"%PDF-")
        ):
            return {
                "path": str(destination),
                "url": safe_url,
                "size_bytes": destination.stat().st_size,
                "cache_hit": True,
            }

        last_error: Exception | None = None
        for attempt in range(self.settings.max_retries):
            fd, temp_name = tempfile.mkstemp(prefix=f".{destination.name}.", dir=destination.parent)
            size = 0
            header = b""
            try:
                with os.fdopen(fd, "wb") as handle:
                    async with self.http.stream("GET", safe_url) as response:
                        if response.is_redirect:
                            location = response.headers.get("location", "")
                            raise DownloadError(
                                "KIPRIS download redirected; rejected until the target is "
                                f"verified: {location[:120]}"
                            )
                        response.raise_for_status()
                        async for chunk in response.aiter_bytes():
                            size += len(chunk)
                            if size > self.settings.max_download_bytes:
                                raise DownloadError(
                                    "KIPRIS download exceeded the configured byte limit."
                                )
                            if len(header) < 16:
                                header += chunk[: 16 - len(header)]
                            handle.write(chunk)
                        handle.flush()
                        os.fsync(handle.fileno())
                if size == 0:
                    raise DownloadError("KIPRIS returned an empty download.")
                if expect_pdf and not header.startswith(b"%PDF-"):
                    raise DownloadError("Downloaded full text is not a valid PDF header.")
                if not expect_pdf and not _looks_like_image(header):
                    raise DownloadError("Downloaded representative drawing is not an image.")
                os.replace(temp_name, destination)
                return {
                    "path": str(destination),
                    "url": safe_url,
                    "size_bytes": size,
                    "cache_hit": False,
                }
            except DownloadError:
                raise
            except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPStatusError) as exc:
                last_error = exc
                retryable = not isinstance(exc, httpx.HTTPStatusError) or (
                    exc.response.status_code in {408, 429} or exc.response.status_code >= 500
                )
                if retryable and attempt + 1 < self.settings.max_retries:
                    await asyncio.sleep(0.5 * (2**attempt))
                    continue
                break
            except OSError as exc:
                raise DownloadError("KIPRIS download could not be written atomically.") from exc
            finally:
                with suppress(FileNotFoundError):
                    os.unlink(temp_name)

        raise DownloadError(
            f"KIPRIS download failed after bounded retries: {last_error.__class__.__name__}"
        ) from last_error

    def extract_pdf(
        self,
        pdf_path: str,
        *,
        section: str,
        pages: str | None,
        chunk: int,
        chunk_chars: int,
    ) -> dict[str, Any]:
        path = Path(pdf_path)
        try:
            reader = PdfReader(path, strict=False)
        except Exception as exc:
            raise DownloadError("Cached KIPRIS PDF is corrupt or unreadable.") from exc
        page_count = len(reader.pages)
        if page_count < 1 or page_count > self.settings.max_pdf_pages:
            raise DownloadError("PDF page count is outside the configured safety limit.")

        requested_range = parse_page_range(pages, page_count)
        extracted: list[tuple[int, str]] = []
        extracted_chars = 0
        max_extracted_chars = self.settings.max_tool_chars * 100
        truncated_for_safety = False
        for index, page in enumerate(reader.pages, 1):
            if requested_range and not (requested_range[0] <= index <= requested_range[1]):
                continue
            try:
                text = page.extract_text() or ""
            except Exception:
                text = ""
            remaining = max_extracted_chars - extracted_chars
            if len(text) > remaining:
                text = text[: max(0, remaining)]
                truncated_for_safety = True
            extracted.append((index, text.strip()))
            extracted_chars += len(text)
            if extracted_chars >= max_extracted_chars:
                truncated_for_safety = True
                break

        selected = self._select_section(extracted, section, requested_range is not None)
        combined = "\n\n".join(f"[p.{number}]\n{text}" for number, text in selected if text)
        if not combined:
            combined = (
                "No extractable text was found in the selected pages. The PDF may be image-only."
            )

        limit = min(max(2_000, chunk_chars), self.settings.max_tool_chars)
        chunks = [combined[start : start + limit] for start in range(0, len(combined), limit)] or [
            ""
        ]
        if chunk < 1 or chunk > len(chunks):
            raise ValidationError(f"chunk must be within 1-{len(chunks)}.")
        page_numbers = [number for number, _ in selected]
        return {
            "section": section,
            "pages": page_numbers,
            "page_count": page_count,
            "chunk": chunk,
            "chunk_count": len(chunks),
            "has_more": chunk < len(chunks),
            "next_chunk": chunk + 1 if chunk < len(chunks) else None,
            "text": chunks[chunk - 1],
            "source_pdf": str(path),
            "truncated_for_safety": truncated_for_safety,
        }

    @staticmethod
    def _select_section(
        pages: list[tuple[int, str]], section: str, explicit_pages: bool
    ) -> list[tuple[int, str]]:
        if explicit_pages or section == "full":
            return pages
        lowered = [(number, text, text.lower()) for number, text in pages]
        keywords = {
            "abstract": ("요약", "초록", "abstract"),
            "claims": ("청구범위", "청구항", "claims"),
            "independent_claims": ("청구범위", "청구항", "claims"),
            "description": ("발명의 설명", "상세한 설명", "description"),
            "embodiments": ("실시예", "실시 형태", "embodiment"),
            "drawings": ("도면의 간단한 설명", "도면", "drawings"),
        }
        selected = [
            (number, text)
            for number, text, low in lowered
            if any(keyword in low for keyword in keywords.get(section, ()))
        ]
        if not selected:
            if section == "abstract":
                selected = pages[: min(5, len(pages))]
            elif section in {"claims", "independent_claims"}:
                selected = pages[-min(10, len(pages)) :]
            else:
                selected = pages
        if section == "independent_claims":
            selected = [(number, _independent_claim_text(text)) for number, text in selected]
        return selected


def _independent_claim_text(text: str) -> str:
    paragraphs = [part.strip() for part in text.split("\n\n") if part.strip()]
    independent = []
    dependent_markers = ("항에 있어서", "항에 기재된", "according to claim")
    for paragraph in paragraphs:
        low = paragraph.lower()
        if any(marker in low for marker in dependent_markers):
            continue
        independent.append(paragraph)
    return "\n\n".join(independent)


def _looks_like_image(header: bytes) -> bool:
    return (
        header.startswith(b"\xff\xd8\xff")
        or header.startswith(b"\x89PNG\r\n\x1a\n")
        or header.startswith((b"GIF87a", b"GIF89a", b"BM", b"II*\x00", b"MM\x00*"))
        or (header.startswith(b"RIFF") and header[8:12] == b"WEBP")
    )
