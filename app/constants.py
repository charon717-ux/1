"""Shared constants for the low-altitude requirement analysis system.

Single source of truth for capacity limits, budget bounds, and other
system-wide configuration that must be consistent across schemas,
services, and agents.
"""

# ---------------------------------------------------------------------------
# Requirement capacity
# ---------------------------------------------------------------------------

#: Maximum number of requirements accepted in a single pipeline run.
#:
#: Why 20 (not 50):
#:   At 20 requirements the deterministic engine processes 190 pairs + 20
#:   unary checks — well within budget. At 50 requirements: 1,225 pairs,
#:   which starts to stress the semantic agent's LLM/tool budgets (current:
#:   max 3 LLM calls, max 6 tool calls). 20 covers the known real-world
#:   scenarios (Jinan multi-department, 10-20 natural-language items). If
#:   future evidence shows 50 is needed and the semantic budgets are raised,
#:   changing this one constant is trivial.
MAX_REQUIREMENTS: int = 20

#: Maximum AtomicFacts returned by a single LLM extraction call.
MAX_FACTS_PER_EXTRACTION: int = 50

#: Maximum character length of a single fact's ``source_text`` field.
MAX_FACT_SOURCE_TEXT_CHARS: int = 2000

#: Maximum character length of a single requirement text.
MAX_REQUIREMENT_CHARS: int = 4000

#: Maximum character length of a single user message accepted by the agent.
MAX_USER_MESSAGE_CHARS: int = 4000
