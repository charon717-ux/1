"""Deterministic input segmentation for F2.9.3 Hybrid Requirement Understanding.

Splits user input into ``Segment`` objects by detecting structural boundaries:
numbered lists, bullet lists, blank-line paragraphs, and single-newline
splits. Returns segment boundaries and metadata only — no business
classification (that is the LLM Fact Extractor's job).

This module replaces the old ``_CLAUSE_SPLIT_PATTERN`` and
``_blank_line_split`` from the legacy ``RequirementResolver``. Unlike those
marker-based classifiers, segmentation only detects **structural** boundaries.
"""

from __future__ import annotations

import re
from typing import Protocol

from app.schemas.domain import StrictModel

# ---------------------------------------------------------------------------
# Segment marker types
# ---------------------------------------------------------------------------


class SegmentMarker(StrictModel):
    """Structural marker detected at a segment boundary."""

    kind: str  # "arabic_dot", "arabic_comma", "arabic_paren", "cn_numeral", "cn_paren",
               # "bullet_dash", "bullet_star", "bullet_dot", "blank_line", "newline", "none"
    prefix: str = ""  # the matched marker text (e.g. "1.", "一、", "-")


class Segment(StrictModel):
    """One structurally-detected input segment."""

    segment_id: str   # stable id: "seg-0", "seg-1", ...
    text: str         # the full text of this segment
    start_char: int   # inclusive, relative to the original message
    end_char: int     # exclusive, relative to the original message
    marker: SegmentMarker


# ---------------------------------------------------------------------------
# Segmentation patterns
# ---------------------------------------------------------------------------

# Match: "1.", "2.", "3." at start of line (with optional leading whitespace)
_ARABIC_DOT_PATTERN = re.compile(r"^\s*(\d+)\s*[.．]\s*")

# Match: "1、", "2、", "3、" at start of line
_ARABIC_COMMA_PATTERN = re.compile(r"^\s*(\d+)\s*[、]\s*")

# Match: "1)", "2)", "3)" at start of line
_ARABIC_PAREN_PATTERN = re.compile(r"^\s*(\d+)\s*[)]\s*")

# Match: "一、", "二、", "三、" at start of line (Chinese numerals)
_CN_NUMERAL_PATTERN = re.compile(
    r"^\s*([一二三四五六七八九十]{1,2})\s*[、．.]\s*"
)

# Match: "（一）", "（二）", "（三）" at start of line
_CN_PAREN_PATTERN = re.compile(
    r"^\s*[（(]\s*([一二三四五六七八九十]{1,2})\s*[）)]\s*"
)

# Match: "- ", "* ", "• " at start of line
_BULLET_PATTERN = re.compile(r"^\s*([\-*•])\s+")

# Segment label for numbering schemes.
_SEGMENT_KINDS: dict[int, str] = {
    0: "arabic_dot",
    1: "arabic_comma",
    2: "arabic_paren",
    3: "cn_numeral",
    4: "cn_paren",
    5: "bullet",
}


# ---------------------------------------------------------------------------
# Protocol
# ---------------------------------------------------------------------------


class InputSegmenter(Protocol):
    """Protocol for text segmentation — testable with Fake implementations."""

    def segment(self, text: str) -> list[Segment]: ...


# ---------------------------------------------------------------------------
# Deterministic implementation
# ---------------------------------------------------------------------------


class DeterministicInputSegmenter:
    """Rule-based text segmentation: find list boundaries and blank lines.

    Detection order (first match wins per line):
    1. Arabic numbered (``1. 2. 3.``)
    2. Arabic comma-numbered (``1、2、3、``)
    3. Arabic parenthetical (``1) 2) 3)``)
    4. Chinese numeral (``一、二、三、``)
    5. Chinese parenthetical (``（一）（二）（三）``)
    6. Bullet (``- / * / •``)
    7. Blank-line separated paragraphs
    8. Single newline as last-resort split
    9. Plain natural language → single segment
    """

    def segment(self, text: str) -> list[Segment]:
        """Split ``text`` into structurally-detected segments."""
        if not text.strip():
            return []

        # --- Step 1: Try list-based splitting ---
        # Split into raw lines, preserving line structure
        raw_lines = text.split("\n")

        # Detect if any line starts with a numbered marker
        has_list_markers = any(
            _detect_list_marker(line) is not None for line in raw_lines
        )

        if has_list_markers:
            return self._segment_by_list_markers(raw_lines)

        # --- Step 2: Try blank-line splitting ---
        blank_blocks = text.split("\n\n")
        meaningful = [b.strip() for b in blank_blocks if b.strip()]
        if len(meaningful) > 1:
            return self._segment_by_blocks(meaningful, text)

        # --- Step 3: Try single-newline splitting (short lines only) ---
        single_lines = [line.strip() for line in text.split("\n") if line.strip()]
        if len(single_lines) > 1 and all(
            len(line) < 200 for line in single_lines
        ):
            # Lines are reasonably short — split on newlines
            return self._segment_lines(single_lines, text)

        # --- Step 4: Single natural-language segment ---
        return [
            Segment(
                segment_id="seg-0",
                text=text.strip(),
                start_char=0,
                end_char=len(text),
                marker=SegmentMarker(kind="none"),
            )
        ]

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _segment_by_list_markers(raw_lines: list[str]) -> list[Segment]:
        """Segment by detecting numbered/bullet markers at line starts."""
        segments: list[Segment] = []
        current_lines: list[str] = []
        current_marker: SegmentMarker | None = None
        current_start: int = 0
        cumulative_offset: int = 0
        seg_index = 0

        for line in raw_lines:
            line_len = len(line) + 1  # +1 for the \n we consume
            stripped = line.strip()

            if not stripped:
                cumulative_offset += line_len
                # Blank line in a list context: separator — append to current
                # if we're building one, otherwise skip.
                if current_lines:
                    current_lines.append(line)
                continue

            detected = _detect_list_marker(line)
            if detected is not None and not current_lines:
                # First marker — start first segment
                current_marker = detected
                current_start = cumulative_offset
                current_lines.append(stripped)
            elif detected is not None and current_lines:
                # New marker — flush current, start new
                seg_text = "\n".join(current_lines)
                end_offset = cumulative_offset
                segments.append(
                    Segment(
                        segment_id=f"seg-{seg_index}",
                        text=seg_text,
                        start_char=current_start,
                        end_char=end_offset,
                        marker=current_marker or SegmentMarker(kind="none"),
                    )
                )
                seg_index += 1
                current_lines = [stripped]
                current_marker = detected
                current_start = cumulative_offset
            else:
                # Continuation line of current segment
                if current_lines:
                    current_lines.append(stripped)
                else:
                    # No marker seen yet — this is preamble before first marker
                    current_lines = [stripped]
                    current_start = cumulative_offset

            cumulative_offset += line_len

        # Flush last segment
        if current_lines:
            seg_text = "\n".join(current_lines)
            end_offset = cumulative_offset
            segments.append(
                Segment(
                    segment_id=f"seg-{seg_index}",
                    text=seg_text,
                    start_char=current_start,
                    end_char=end_offset,
                    marker=current_marker or SegmentMarker(kind="none"),
                )
            )

        return segments

    @staticmethod
    def _segment_by_blocks(blocks: list[str], original: str) -> list[Segment]:
        """Segment blank-line-separated blocks."""
        segments: list[Segment] = []
        search_from = 0
        for i, block in enumerate(blocks):
            pos = original.find(block, search_from)
            if pos == -1:
                # Fallback: use accumulated offset
                pos = search_from
            segments.append(
                Segment(
                    segment_id=f"seg-{i}",
                    text=block.strip(),
                    start_char=pos,
                    end_char=pos + len(block),
                    marker=SegmentMarker(kind="blank_line"),
                )
            )
            search_from = pos + len(block)
        return segments

    @staticmethod
    def _segment_lines(lines: list[str], original: str) -> list[Segment]:
        """Segment by single newlines (for short-line inputs)."""
        segments: list[Segment] = []
        for i, line in enumerate(lines):
            pos = original.find(line, 0 if i == 0 else segments[-1].end_char)
            if pos == -1:
                pos = 0
            segments.append(
                Segment(
                    segment_id=f"seg-{i}",
                    text=line,
                    start_char=pos,
                    end_char=pos + len(line),
                    marker=SegmentMarker(kind="newline"),
                )
            )
        return segments


def _detect_list_marker(line: str) -> SegmentMarker | None:
    """If ``line`` starts with a list marker, return it; otherwise None."""
    m = _ARABIC_DOT_PATTERN.match(line)
    if m:
        return SegmentMarker(kind="arabic_dot", prefix=m.group(0).strip())
    m = _ARABIC_COMMA_PATTERN.match(line)
    if m:
        return SegmentMarker(kind="arabic_comma", prefix=m.group(0).strip())
    m = _ARABIC_PAREN_PATTERN.match(line)
    if m:
        return SegmentMarker(kind="arabic_paren", prefix=m.group(0).strip())
    m = _CN_NUMERAL_PATTERN.match(line)
    if m:
        return SegmentMarker(kind="cn_numeral", prefix=m.group(0).strip())
    m = _CN_PAREN_PATTERN.match(line)
    if m:
        return SegmentMarker(kind="cn_paren", prefix=m.group(0).strip())
    m = _BULLET_PATTERN.match(line)
    if m:
        char = m.group(1)
        kind = {"-": "bullet_dash", "*": "bullet_star", "•": "bullet_dot"}.get(
            char, "bullet"
        )
        return SegmentMarker(kind=kind, prefix=m.group(0).strip())
    return None
