from __future__ import annotations

from pathlib import Path

from app.parsers.base import DocumentParseError, DocumentParser
from app.parsers.docx import DocxDocumentParser
from app.parsers.pdf import PdfDocumentParser
from app.parsers.text import MarkdownParser, PlainTextParser
from app.parsers.xlsx import XlsxDocumentParser
from app.schemas.documents import ParsedDocument


class ParserRegistry:
    def __init__(self, parsers: list[DocumentParser]) -> None:
        self._parsers = {extension: parser for parser in parsers for extension in parser.extensions}

    def parse(self, filename: str, content: bytes) -> ParsedDocument:
        extension = Path(filename).suffix.lower()
        parser = self._parsers.get(extension)
        if parser is None:
            raise DocumentParseError(
                code="FILE_EXTENSION_NOT_ALLOWED",
                message="Document extension is not supported",
                status_code=415,
            )
        try:
            return parser.parse(content)
        except DocumentParseError:
            raise
        except Exception as exc:
            raise DocumentParseError(
                code="DOCUMENT_PARSE_FAILED",
                message="Document could not be parsed",
            ) from exc


def build_default_parser_registry() -> ParserRegistry:
    return ParserRegistry(
        [
            PlainTextParser(),
            MarkdownParser(),
            PdfDocumentParser(),
            DocxDocumentParser(),
            XlsxDocumentParser(),
        ]
    )
