"""JSON file storage backend."""

from __future__ import annotations

import json
from pathlib import Path

from platformdirs import user_data_dir

from vocal_analyzer.models.session import Session

DEFAULT_DIR = Path(user_data_dir("vocal-analyzer"))
DEFAULT_FILE = DEFAULT_DIR / "history.json"


class JsonStorage:
    """Persists sessions to a local JSON file."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or DEFAULT_FILE

    def _read_all(self) -> list[dict]:
        if not self.path.exists():
            return []
        text = self.path.read_text()
        if not text.strip():
            return []
        return json.loads(text)

    def _write_all(self, data: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, indent=2))

    def save_session(self, session: Session) -> None:
        data = self._read_all()
        data.append(session.to_dict())
        self._write_all(data)

    def list_sessions(self, limit: int | None = None) -> list[Session]:
        data = self._read_all()
        # Most recent first
        data.reverse()
        if limit is not None:
            data = data[:limit]
        return [Session.from_dict(d) for d in data]

    def get_session(self, session_id: str) -> Session | None:
        for d in self._read_all():
            if d["id"] == session_id or d["id"].startswith(session_id):
                return Session.from_dict(d)
        return None

    def get_latest(self, n: int = 1) -> list[Session]:
        return self.list_sessions(limit=n)
