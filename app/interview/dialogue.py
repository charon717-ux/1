from __future__ import annotations

from typing import Protocol


class InterviewDialogueModel(Protocol):
    async def compose_follow_up(
        self,
        *,
        questions: list[str],
        known_facts: list[str],
    ) -> str: ...


class DeterministicInterviewDialogueModel:
    """Offline conversational renderer; gap selection stays in deterministic code."""

    async def compose_follow_up(
        self,
        *,
        questions: list[str],
        known_facts: list[str],
    ) -> str:
        acknowledgement = (
            f"我已经记录了{known_facts[0]}。" if known_facts else "我已经开始整理这项需求。"
        )
        if len(questions) == 1:
            follow_up = questions[0]
        else:
            follow_up = "；另外，".join(questions)
        return f"{acknowledgement}为了继续完善需求，还想请你确认：{follow_up}"
