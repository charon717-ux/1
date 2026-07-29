from __future__ import annotations

from io import BytesIO

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.parsers.base import DocumentParseError
from app.schemas.documents import ParsedDocument


class PdfDocumentParser:
    extensions = frozenset({".pdf"})

    def parse(self, content: bytes) -> ParsedDocument:
        try:
            reader = PdfReader(BytesIO(content), strict=False)
            pages = [(page.extract_text() or "").strip() for page in reader.pages]
        except (PdfReadError, ValueError, TypeError) as exc:
            raise DocumentParseError(
                code="DOCUMENT_PARSE_FAILED",
                message="PDF document could not be parsed",
            ) from exc
        text = "\n\n".join(page for page in pages if page).strip()
        if not text:
            raise DocumentParseError(
                code="OCR_NOT_AVAILABLE",
                message="PDF contains no extractable text; OCR is not enabled",
            )
        return ParsedDocument(
            text=text,
            metadata={
                "parser": "pypdf",
                "page_count": len(reader.pages),
                "character_count": len(text),
            },
        )
