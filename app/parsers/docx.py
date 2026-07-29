from __future__ import annotations

from io import BytesIO

from docx import Document
from docx.opc.exceptions import PackageNotFoundError

from app.parsers.base import DocumentParseError
from app.schemas.documents import ParsedDocument


class DocxDocumentParser:
    extensions = frozenset({".docx"})

    def parse(self, content: bytes) -> ParsedDocument:
        try:
            document = Document(BytesIO(content))
            blocks = [paragraph.text.strip() for paragraph in document.paragraphs]
            for table in document.tables:
                for row in table.rows:
                    blocks.append("\t".join(cell.text.strip() for cell in row.cells))
        except (PackageNotFoundError, ValueError, KeyError) as exc:
            raise DocumentParseError(
                code="DOCUMENT_PARSE_FAILED",
                message="DOCX document could not be parsed",
            ) from exc
        text = "\n".join(block for block in blocks if block).strip()
        if not text:
            raise DocumentParseError(
                code="DOCUMENT_TEXT_EMPTY",
                message="DOCX document contains no extractable text",
            )
        return ParsedDocument(
            text=text,
            metadata={
                "parser": "python-docx",
                "paragraph_count": len(document.paragraphs),
                "table_count": len(document.tables),
                "character_count": len(text),
            },
        )
