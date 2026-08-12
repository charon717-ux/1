"""Three-State Regression A/B/C — validates _final_status() after Fix 1.

Tests:
  A: deterministic analysis completed WITH conflicts → COMPLETED
  B: deterministic analysis completed with ZERO conflicts → COMPLETED (the Fix 1 bug)
  C: deterministic analysis NEVER executed, completeness blocking + abstention → NEEDS_MORE_INFORMATION
"""

from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_PROJECT_ROOT))

from app.services.hybrid_conflict_workflow import HybridConflictWorkflow
from app.schemas.semantic_conflict import FinalStatus


class _FakeRelation:
    """Minimal fake for RequirementRelation — only fields _final_status reads."""

    def __init__(self, *, requires_human_review: bool = False) -> None:
        self.requires_human_review = requires_human_review


class _FakeGraph:
    """Minimal fake for DependencyGraph."""

    def __init__(self, *, cycles: bool = False) -> None:
        self.cycles = cycles


class _FakeDeterministic:
    """Minimal fake for ConflictAnalysisResponse — only fields _final_status reads."""

    def __init__(self, relations=None, *, cycles: bool = False) -> None:
        self.relations = relations or []
        self.dependency_graph = _FakeGraph(cycles=cycles)


def make_deterministic(relations=None, *, cycles=False):
    """Build a minimal fake for ConflictAnalysisResponse."""
    return _FakeDeterministic(relations=relations, cycles=cycles)


def test_a_completed_with_conflicts():
    """A: Deterministic analysis completed WITH conflicts → COMPLETED."""
    wf = HybridConflictWorkflow.__new__(HybridConflictWorkflow)
    deterministic = make_deterministic(relations=[
        _FakeRelation(requires_human_review=False),
    ])
    state = {
        "deterministic": deterministic,
        "merge_result": None,
        "decisions": [],
        "completeness_blocking": ["Some gap"],
        "error_code": None,
        "security_flags": None,
    }
    status = wf._final_status(state)
    assert status == FinalStatus.COMPLETED, (
        f"A FAIL: expected COMPLETED, got {status}"
    )
    print(f"  A: PASS (deterministic with conflicts → {status.value})")


def test_b_completed_no_conflicts():
    """B: Deterministic analysis completed with ZERO conflicts → COMPLETED.

    This is the Fix 1 regression: before the fix, completeness_blocking
    would override and return NEEDS_MORE_INFORMATION even though
    the deterministic analysis had completed successfully.
    """
    wf = HybridConflictWorkflow.__new__(HybridConflictWorkflow)
    deterministic = make_deterministic(relations=[])  # Zero conflicts!
    state = {
        "deterministic": deterministic,
        "merge_result": None,
        "decisions": [],
        "completeness_blocking": ["Information gap: missing logistics time"],  # Should NOT override
        "error_code": None,
        "security_flags": None,
    }
    status = wf._final_status(state)
    assert status == FinalStatus.COMPLETED, (
        f"B FAIL: expected COMPLETED, got {status}. "
        f"completeness_blocking should NOT override completed deterministic analysis."
    )
    print(f"  B: PASS (deterministic zero-conflict + blocking → {status.value})")


def test_c_analysis_not_executed():
    """C: Deterministic analysis NEVER executed → NEEDS_MORE_INFORMATION."""
    wf = HybridConflictWorkflow.__new__(HybridConflictWorkflow)
    # Simulate the A08 scenario: insufficient info → deterministic never ran
    state = {
        "deterministic": None,  # Never executed
        "merge_result": None,
        "decisions": [
            type("FakeDecision", (), {"abstained": True})(),
        ],
        "completeness_blocking": ["Cannot determine logistics time"],
        "error_code": None,
        "security_flags": None,
    }
    status = wf._final_status(state)
    assert status == FinalStatus.NEEDS_MORE_INFORMATION, (
        f"C FAIL: expected NEEDS_MORE_INFORMATION, got {status}"
    )
    print(f"  C: PASS (no deterministic + blocking + abstention → {status.value})")


def test_c2_analysis_not_executed_no_blocking():
    """C2: No deterministic, no blocking, no abstention → still COMPLETED (edge case)."""
    wf = HybridConflictWorkflow.__new__(HybridConflictWorkflow)
    state = {
        "deterministic": None,
        "merge_result": None,
        "decisions": [],
        "completeness_blocking": [],
        "error_code": None,
        "security_flags": None,
    }
    status = wf._final_status(state)
    assert status == FinalStatus.COMPLETED, (
        f"C2 FAIL: expected COMPLETED, got {status}"
    )
    print(f"  C2: PASS (no deterministic, no gaps → {status.value})")


if __name__ == "__main__":
    print("Three-State Regression A/B/C:")
    passed = 0
    failed = 0
    for test in [test_a_completed_with_conflicts, test_b_completed_no_conflicts,
                 test_c_analysis_not_executed, test_c2_analysis_not_executed_no_blocking]:
        try:
            test()
            passed += 1
        except AssertionError as e:
            print(f"  {e}")
            failed += 1
        except Exception as e:
            print(f"  ERROR: {e}")
            failed += 1

    print(f"\nResults: {passed} PASS, {failed} FAIL")
    if failed:
        sys.exit(1)
