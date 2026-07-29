from __future__ import annotations

from app.parsers.base import DocumentParseError
from app.schemas.documents import ParsedDocument


class PlainTextParser:
    extensions = frozenset({".txt"})

    def parse(self, content: bytes) -> ParsedDocument:
        text = _decode_utf8(content)
        return ParsedDocument(
            text=text,
            metadata={"parser": "plain_text", "character_count": len(text)},
        )


class MarkdownParser:
    extensions = frozenset({".md"})

    def parse(self, content: bytes) -> ParsedDocument:
        text = _decode_utf8(content)
        return ParsedDocument(
            text=text,
            metadata={"parser": "markdown", "character_count": len(text)},
        )


def _decode_utf8(content: bytes) -> str:
    if b"\x00" in content:
        raise DocumentParseError(
            code="TEXT_ENCODING_INVALID",
            message="Text document must be UTF-8 without binary null bytes",
        )
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DocumentParseError(
            code="TEXT_ENCODING_INVALID",
            message="Text document must use UTF-8 encoding",
        ) from exc
