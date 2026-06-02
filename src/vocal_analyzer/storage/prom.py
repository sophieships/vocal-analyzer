"""Local-first storage for patient-reported outcome responses."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from json import JSONDecodeError
from pathlib import Path
from typing import Final

from platformdirs import user_data_dir

from vocal_analyzer.prom.tvq_mtf import TVQ_MTF_SCHEMA_VERSION, TVQMtfResponse

DEFAULT_ROOT: Final[Path] = Path(user_data_dir("vocal-analyzer")) / "prom"
TVQ_MTF_RESPONSES_FILENAME: Final[str] = "tvq_mtf_responses.v1.jsonl"


class PromStorageError(Exception):
    """Base class for PROM storage errors."""


class UnsupportedPromSchemaVersionError(PromStorageError):
    """A persisted PROM row uses an unsupported schema."""

    def __init__(self, found: str, expected: str = TVQ_MTF_SCHEMA_VERSION) -> None:
        super().__init__(
            f"Unsupported PROM schema_version {found!r}; expected {expected!r}"
        )
        self.found = found
        self.expected = expected


class PromStore:
    """Append-only local PROM response store."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or DEFAULT_ROOT
        self.root.mkdir(parents=True, exist_ok=True)

    @property
    def tvq_mtf_path(self) -> Path:
        return self.root / TVQ_MTF_RESPONSES_FILENAME

    def create_tvq_mtf_response(
        self,
        *,
        responses: tuple[int, ...],
        created_at: str | None = None,
        notes: str | None = None,
        linked_job_id: str | None = None,
        response_id: str | None = None,
    ) -> TVQMtfResponse:
        row = TVQMtfResponse(
            id=response_id or uuid.uuid4().hex[:12],
            created_at=created_at or _now_iso(),
            responses=responses,
            notes=notes,
            linked_job_id=linked_job_id,
        )
        self._append(row)
        return row

    def list_tvq_mtf_responses(self, *, limit: int = 100) -> list[TVQMtfResponse]:
        if limit < 1:
            raise ValueError("limit must be positive")
        rows = self._read_all()
        rows.sort(
            key=lambda row: (_created_at_sort_key(row.created_at), row.id),
            reverse=True,
        )
        return rows[:limit]

    def _append(self, row: TVQMtfResponse) -> None:
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            with self.tvq_mtf_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row.to_dict(), sort_keys=True))
                handle.write("\n")
        except OSError as exc:
            raise PromStorageError("Failed to append PROM response row.") from exc

    def _read_all(self) -> list[TVQMtfResponse]:
        if not self.tvq_mtf_path.exists():
            return []
        rows: list[TVQMtfResponse] = []
        try:
            lines = self.tvq_mtf_path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            raise PromStorageError("Failed to read PROM response rows.") from exc
        for line_number, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                data = json.loads(line)
                found = str(data.get("schema_version"))
                if found != TVQ_MTF_SCHEMA_VERSION:
                    raise UnsupportedPromSchemaVersionError(found=found)
                rows.append(TVQMtfResponse.from_dict(data))
            except UnsupportedPromSchemaVersionError:
                raise
            except (JSONDecodeError, KeyError, TypeError, ValueError) as exc:
                raise PromStorageError(
                    f"Malformed PROM row {line_number} in {self.tvq_mtf_path}"
                ) from exc
        return rows


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _created_at_sort_key(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return datetime.min.replace(tzinfo=UTC)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)
