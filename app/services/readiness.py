from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.db.session import Database


@dataclass(frozen=True, slots=True)
class ReadinessResult:
    ready: bool
    checks: dict[str, str]


class ReadinessProbe(Protocol):
    async def check(self) -> ReadinessResult: ...


class DatabaseReadinessProbe:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def check(self) -> ReadinessResult:
        try:
            async with self._database.engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except (SQLAlchemyError, OSError):
            return ReadinessResult(ready=False, checks={"database": "unavailable"})
        return ReadinessResult(ready=True, checks={"database": "ok"})
