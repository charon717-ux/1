from __future__ import annotations

from io import BytesIO

from openpyxl import load_workbook

from app.parsers.base import DocumentParseError
from app.schemas.documents import ParsedDocument, ParsedTable


class XlsxDocumentParser:
    extensions = frozenset({".xlsx"})

    def parse(self, content: bytes) -> ParsedDocument:
        try:
            workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
        except (ValueError, KeyError, OSError) as exc:
            raise DocumentParseError(
                code="DOCUMENT_PARSE_FAILED",
                message="XLSX document could not be parsed",
            ) from exc

        tables: list[ParsedTable] = []
        text_lines: list[str] = []
        try:
            for sheet in workbook.worksheets:
                rows: list[list[str | None]] = []
                for values in sheet.iter_rows(values_only=True):
                    normalized = [_normalize_cell(value) for value in values]
                    if any(value is not None for value in normalized):
                        rows.append(normalized)
                        text_lines.append("\t".join(value or "" for value in normalized))
                tables.append(ParsedTable(name=sheet.title, rows=rows))
        finally:
            workbook.close()

        text = "\n".join(text_lines).strip()
        if not text:
            raise DocumentParseError(
                code="DOCUMENT_TEXT_EMPTY",
                message="XLSX document contains no non-empty cells",
            )
        return ParsedDocument(
            text=text,
            metadata={
                "parser": "openpyxl",
                "sheet_count": len(tables),
                "sheet_names": [table.name for table in tables],
                "row_count": sum(len(table.rows) for table in tables),
                "character_count": len(text),
            },
            tables=tables,
        )


def _normalize_cell(value: object) -> str | None:
    if value is None:
        return None
    normalized = str(value).strip()
    return normalized or None
