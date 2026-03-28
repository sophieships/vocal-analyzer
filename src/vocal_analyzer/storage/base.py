"""Storage backend protocol."""

from __future__ import annotations

from typing import Protocol

from vocal_analyzer.models.session import Session


class StorageBackend(Protocol):
    """Abstract interface for session persistence."""

    def save_session(self, session: Session) -> None: ...

    def list_sessions(self, limit: int | None = None) -> list[Session]: ...

    def get_session(self, session_id: str) -> Session | None: ...

    def get_latest(self, n: int = 1) -> list[Session]: ...
