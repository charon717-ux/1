"""Repository for persisting and retrieving agent conversation state."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ConversationStateRecord
from app.schemas.conversation_state import ConversationState


class ConversationStateRepository:
    """Persists ``ConversationState`` to the ``conversation_states`` table."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, state: ConversationState) -> None:
        """Insert or update (upsert) the conversation state."""
        record = ConversationStateRecord(
            conversation_id=state.conversation_id,
            turn_index=state.turn_index,
            last_action=state.last_action,
            original_message=state.original_message,
            state_json=state.model_dump(mode="json"),
            created_at=state.created_at,
            updated_at=state.updated_at,
        )
        await self._session.merge(record)
        await self._session.flush()

    async def get(self, conversation_id: str) -> ConversationState | None:
        """Load the persisted state, or None if this is the first turn."""
        record = await self._session.get(ConversationStateRecord, conversation_id)
        if record is None:
            return None
        return ConversationState.model_validate(
            {**record.state_json, "conversation_id": record.conversation_id}
        )

    async def delete(self, conversation_id: str) -> bool:
        """Remove persisted state for a conversation. Returns True if deleted."""
        record = await self._session.get(ConversationStateRecord, conversation_id)
        if record is None:
            return False
        await self._session.delete(record)
        await self._session.flush()
        return True
