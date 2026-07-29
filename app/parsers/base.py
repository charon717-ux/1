from __future__ import annotations

from typing import Protocol

from app.schemas.documents import ParsedDocument


class DocumentParseError(ValueError):
    def __init__(self, *, code: str, message: str, status_code: int = 422) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class DocumentParser(Protocol):
    extensions: frozenset[str]

    def parse(self, content: bytes) -> ParsedDocument: ...
