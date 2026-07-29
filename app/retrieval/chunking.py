from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TextChunk:
    ordinal: int
    content: str
    start_char: int
    end_char: int


class DeterministicTextChunker:
    """Split text into stable overlapping character windows without rewriting content."""

    def __init__(self, *, max_chars: int = 500, overlap_chars: int = 50) -> None:
        if max_chars < 8:
            raise ValueError("max_chars must be at least 8")
        if overlap_chars < 0 or overlap_chars >= max_chars:
            raise ValueError("overlap_chars must be non-negative and smaller than max_chars")
        self.max_chars = max_chars
        self.overlap_chars = overlap_chars

    def split(self, text: str) -> list[TextChunk]:
        if not text:
            return []

        chunks: list[TextChunk] = []
        start = 0
        ordinal = 0
        while start < len(text):
            end = min(start + self.max_chars, len(text))
            if end < len(text):
                end = self._preferred_boundary(text, start, end)
            content = text[start:end]
            if content:
                chunks.append(
                    TextChunk(
                        ordinal=ordinal,
                        content=content,
                        start_char=start,
                        end_char=end,
                    )
                )
                ordinal += 1
            if end >= len(text):
                break
            start = max(start + 1, end - self.overlap_chars)
        return chunks

    @staticmethod
    def _preferred_boundary(text: str, start: int, hard_end: int) -> int:
        minimum = start + max(1, (hard_end - start) // 2)
        for marker in ("\n\n", "\n", "。", "；", ". ", "; "):
            position = text.rfind(marker, minimum, hard_end)
            if position >= minimum:
                return position + len(marker)
        return hard_end
