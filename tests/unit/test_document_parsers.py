from __future__ import annotations

from io import BytesIO

import pytest
from pypdf import PdfWriter

from app.parsers.base import DocumentParseError
from app.parsers.registry import build_default_parser_registry
from tests.helpers.documents import make_docx, make_pdf, make_xlsx


@pytest.mark.parametrize(
    ("filename", "content", "expected"),
    [
        ("note.txt", "河道巡查文本".encode(), "河道巡查文本"),
        ("note.md", "# 巡查需求\n需要结构化处理。".encode(), "结构化处理"),
        ("note.docx", make_docx("DOCX 河道巡查"), "DOCX 河道巡查"),
        (
            "note.xlsx",
            make_xlsx([["场景", "问题"], ["河道巡查", "覆盖不足"]]),
            "河道巡查",
        ),
        ("note.pdf", make_pdf("River inspection requirement"), "River inspection"),
    ],
    ids=["txt", "markdown", "docx", "xlsx", "pdf"],
)
def test_default_registry_extracts_supported_documents(
    filename: str, content: bytes, expected: str
) -> None:
    parsed = build_default_parser_registry().parse(filename, content)

    assert expected in parsed.text
    assert parsed.metadata["parser"]


def test_pdf_without_extractable_text_reports_ocr_boundary() -> None:
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    output = BytesIO()
    writer.write(output)

    with pytest.raises(DocumentParseError) as exc_info:
        build_default_parser_registry().parse("scan.pdf", output.getvalue())

    assert exc_info.value.code == "OCR_NOT_AVAILABLE"
    assert "content" not in str(exc_info.value).lower()


def test_invalid_utf8_text_is_rejected() -> None:
    with pytest.raises(DocumentParseError) as exc_info:
        build_default_parser_registry().parse("note.txt", b"\xff\xfe\x00")

    assert exc_info.value.code == "TEXT_ENCODING_INVALID"
