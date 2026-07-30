from __future__ import annotations

from io import BytesIO

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.parsers.base import DocumentParseError
from app.schemas.documents import ParsedDocument, ParsedPage

# Separator inserted between page texts so offsets remain stable and recoverable.
_PAGE_SEPARATOR = "\n\n"

# Parser version is recorded with every parse so downstream locators can be
# re-validated if the page-mapping algorithm ever changes.
PARSER_VERSION = "pypdf-page-aware-v1"


class PdfDocumentParser:
    extensions = frozenset({".pdf"})

    def parse(self, content: bytes) -> ParsedDocument:
        try:
            reader = PdfReader(BytesIO(content), strict=False)
        except (PdfReadError, ValueError, TypeError) as exc:
            raise DocumentParseError(
                code="DOCUMENT_PARSE_FAILED",
                message="PDF document could not be opened",
            ) from exc

        pages: list[ParsedPage] = []
        full_parts: list[str] = []
        cursor = 0
        hit_extractable = False
        for index, page in enumerate(reader.pages, start=1):
            page_text = (page.extract_text() or "").strip()
            if page_text:
                hit_extractable = True
            start = cursor
            part = page_text if page_text else ""
            full_parts.append(part)
            end = start + len(part)
            # Keep the page span even when empty so page ordering is preserved;
            # blank scanned pages are marked via locator_type="unavailable" later.
            pages.append(
                ParsedPage(
                    page_number=index,
                    start_char=start,
                    end_char=end,
                    text=part,
                )
            )
            cursor = end + len(_PAGE_SEPARATOR)

        text = _PAGE_SEPARATOR.join(full_parts).strip()
        if not text:
            raise DocumentParseError(
                code="OCR_NOT_AVAILABLE",
                message="PDF contains no extractable text; OCR is not enabled",
            )
        if not hit_extractable:
            raise DocumentParseError(
                code="OCR_NOT_AVAILABLE",
                message="PDF contains no extractable text; OCR is not enabled",
            )
        return ParsedDocument(
            text=text,
            metadata={
                "parser": "pypdf",
                "parser_version": PARSER_VERSION,
                "page_count": len(reader.pages),
                "character_count": len(text),
                "page_aware": True,
            },
            pages=pages,
        )
