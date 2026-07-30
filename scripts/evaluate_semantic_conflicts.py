"""Thin CLI entry point: ``python -m scripts.evaluate_semantic_conflicts``."""

from __future__ import annotations

from app.evaluation.semantic_conflicts.runner import main

if __name__ == "__main__":
    raise SystemExit(main())
