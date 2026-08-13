"""Deterministic backfill of clear-format parameters at the extraction boundary.

Wraps any ``InterviewExtractionModel`` (LLM or offline fake) so that
unambiguous expressions are captured into the existing structured fields
regardless of what the inner model returns:

* a clear ``HH:MM-HH:MM`` window (with optional ``上午/下午`` prefix) always
  becomes the canonical ``timeliness_requirement`` text;
* clear altitude expressions (``N米以下`` / ``N-M米``) are appended to
  ``constraints``, deduplicated against the inner model's output.

The inner model still supplies fuzzy semantics (scenario, objects, department,
business problem); this layer only guarantees the formats the phase spec calls
out. ``09:00-11:00`` reaching the structured fields must never depend on model
randomness.
"""

from __future__ import annotations

from app.domain.parameter_parser import canonical_time_window, parse_altitudes
from app.interview.fake_model import InterviewExtractionModel
from app.schemas.interviews import ExtractedRequirementFields

#: Prompt-version tag surfaced in ``InterviewSession.prompt_version`` so audit
#: traces show the deterministic boundary was applied.
DETERMINISTIC_PARAMETER_VERSION = "deterministic-parameter-v1"


class DeterministicParameterInterviewModel:
    """Wrap an extraction model and backfill clear-format parameters."""

    prompt_version = DETERMINISTIC_PARAMETER_VERSION

    def __init__(self, inner: InterviewExtractionModel) -> None:
        self._inner = inner
        self.prompt_version = (
            f"{getattr(inner, 'prompt_version', 'unknown')}+{DETERMINISTIC_PARAMETER_VERSION}"
        )

    async def extract(self, text: str) -> ExtractedRequirementFields:
        extracted = await self._inner.extract(text)
        return _backfill_clear_parameters(text, extracted)


def _backfill_clear_parameters(
    text: str, extracted: ExtractedRequirementFields
) -> ExtractedRequirementFields:
    """Deterministically override/fill only the clear-format fields."""
    canonical = canonical_time_window(text)
    if canonical is not None:
        # Clear formats win: never let model randomness drop a structured window.
        extracted.timeliness_requirement = canonical

    explicit_altitudes = parse_altitudes(text)
    if explicit_altitudes:
        non_altitude_constraints = [
            constraint for constraint in extracted.constraints if not parse_altitudes(constraint)
        ]
        extracted.constraints = [*non_altitude_constraints, *explicit_altitudes]
    return extracted
