"""Local-first storage for blind listening-test ratings.

The listening-test module deliberately stores research data as plain local
files under the app data directory. Audio stimuli stay on the researcher's
machine, browser payloads expose only randomized trial IDs, and rating rows
carry a schema version so future modeling code can migrate them explicitly.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import random
import re
import secrets
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final, Literal

from platformdirs import user_data_dir

logger = logging.getLogger(__name__)

SCHEMA_VERSION: Final[str] = "1"
MANIFEST_SCHEMA_VERSION: Final[str] = "1"
DEFAULT_CONSENT_VERSION: Final[str] = "perceived-gender-listening-v1"
DEFAULT_ROOT: Final[Path] = Path(user_data_dir("vocal-analyzer")) / "listening-tests"
MANIFEST_FILENAME: Final[str] = "stimuli.v1.json"
RATINGS_FILENAME: Final[str] = "ratings.v1.jsonl"

RatingResponse = Literal["masculine", "feminine", "androgynous", "uncertain"]
TrialKind = Literal["calibration", "rating", "attention_check"]
CollectionMode = Literal["research", "community_validation"]

RATING_RESPONSES: Final[frozenset[str]] = frozenset(
    {"masculine", "feminine", "androgynous", "uncertain"}
)
RATER_GROUPS: Final[frozenset[str]] = frozenset(
    {"cis", "trans", "nonbinary", "prefer_not_to_say"}
)
COLLECTION_MODES: Final[frozenset[str]] = frozenset(
    {"research", "community_validation"}
)
DEFAULT_COMMUNITY_BALANCE_METADATA_KEY: Final[str] = "sampling_bucket"
DEFAULT_COMMUNITY_MAX_RATING_TRIALS: Final[int] = 12
DEFAULT_COMMUNITY_SESSIONS_PER_DAY: Final[int] = 1
_ID_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}$")
_METADATA_KEY_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


class ListeningTestError(Exception):
    """Base class for listening-test storage errors."""


class UnsupportedSchemaVersionError(ListeningTestError):
    """A persisted listening-test artifact uses an unsupported schema."""

    def __init__(self, found: str, expected: str = SCHEMA_VERSION) -> None:
        super().__init__(
            f"Unsupported schema_version {found!r}; this build understands {expected!r}",
        )
        self.found = found
        self.expected = expected


class StimulusManifestError(ListeningTestError):
    """The local stimulus manifest is missing or malformed."""

    def __init__(self, message: str, *, reason: str | None = None) -> None:
        super().__init__(message)
        self.reason = reason


class SessionNotFoundError(ListeningTestError):
    """Raised when a listening-test session is not present on disk."""


class TrialNotFoundError(ListeningTestError):
    """Raised when a trial ID is not part of a session schedule."""


class AttentionCheckFailedError(ListeningTestError):
    """Raised when a rater fails an attention-check trial."""


class DuplicateRatingError(ListeningTestError):
    """Raised when a trial already has an accepted rating."""


class SessionRateLimitError(ListeningTestError):
    """Raised when a participant has started too many local sessions."""


@dataclass(frozen=True)
class ListeningStimulus:
    """A locally configured audio stimulus."""

    id: str
    audio_path: Path
    calibration: bool = False
    attention_expected_response: RatingResponse | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def kind(self) -> TrialKind:
        if self.attention_expected_response is not None:
            return "attention_check"
        if self.calibration:
            return "calibration"
        return "rating"


@dataclass(frozen=True)
class SessionTrial:
    """One blinded trial in a randomized listening session."""

    id: str
    position: int
    stimulus_id: str
    kind: TrialKind

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "position": self.position,
            "stimulus_id": self.stimulus_id,
            "kind": self.kind,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SessionTrial:
        kind = str(data["kind"])
        if kind not in {"calibration", "rating", "attention_check"}:
            raise ValueError(f"unknown trial kind: {kind!r}")
        return cls(
            id=str(data["id"]),
            position=int(data["position"]),
            stimulus_id=str(data["stimulus_id"]),
            kind=kind,  # type: ignore[arg-type]
        )


@dataclass(frozen=True)
class ListeningSession:
    """A consented, anonymized listening-test session."""

    id: str
    participant_hash: str
    consent_version: str
    rater_group: str | None
    created_at: str
    randomization_seed: str
    trials: tuple[SessionTrial, ...]
    rated_trial_ids: tuple[str, ...] = ()
    attention_failures: tuple[str, ...] = ()
    completed_at: str | None = None
    collection_mode: CollectionMode = "research"
    max_rating_trials: int | None = None
    balance_by_metadata_key: str | None = None
    schema_version: str = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "id": self.id,
            "participant_hash": self.participant_hash,
            "consent_version": self.consent_version,
            "rater_group": self.rater_group,
            "created_at": self.created_at,
            "randomization_seed": self.randomization_seed,
            "trials": [trial.to_dict() for trial in self.trials],
            "rated_trial_ids": list(self.rated_trial_ids),
            "attention_failures": list(self.attention_failures),
            "completed_at": self.completed_at,
            "collection_mode": self.collection_mode,
            "max_rating_trials": self.max_rating_trials,
            "balance_by_metadata_key": self.balance_by_metadata_key,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ListeningSession:
        found = str(data.get("schema_version"))
        if found != SCHEMA_VERSION:
            raise UnsupportedSchemaVersionError(found=found)
        return cls(
            id=str(data["id"]),
            participant_hash=str(data["participant_hash"]),
            consent_version=str(data["consent_version"]),
            rater_group=(
                str(data["rater_group"]) if data.get("rater_group") is not None else None
            ),
            created_at=str(data["created_at"]),
            randomization_seed=str(data["randomization_seed"]),
            trials=tuple(SessionTrial.from_dict(row) for row in data.get("trials", ())),
            rated_trial_ids=tuple(str(value) for value in data.get("rated_trial_ids", ())),
            attention_failures=tuple(
                str(value) for value in data.get("attention_failures", ())
            ),
            completed_at=(
                str(data["completed_at"]) if data.get("completed_at") is not None else None
            ),
            collection_mode=_validate_collection_mode(
                str(data.get("collection_mode", "research"))
            ),
            max_rating_trials=(
                int(data["max_rating_trials"])
                if data.get("max_rating_trials") is not None
                else None
            ),
            balance_by_metadata_key=(
                str(data["balance_by_metadata_key"])
                if data.get("balance_by_metadata_key") is not None
                else None
            ),
            schema_version=found,
        )


@dataclass(frozen=True)
class RatingRecord:
    """One accepted listening-test rating row."""

    id: str
    session_id: str
    participant_hash: str
    rater_group: str | None
    trial_id: str
    stimulus_id: str
    trial_kind: TrialKind
    perceived_gender: RatingResponse
    confidence: int
    created_at: str
    reaction_time_ms: int | None = None
    collection_mode: CollectionMode = "research"
    schema_version: str = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "id": self.id,
            "session_id": self.session_id,
            "participant_hash": self.participant_hash,
            "rater_group": self.rater_group,
            "trial_id": self.trial_id,
            "stimulus_id": self.stimulus_id,
            "trial_kind": self.trial_kind,
            "perceived_gender": self.perceived_gender,
            "confidence": self.confidence,
            "reaction_time_ms": self.reaction_time_ms,
            "collection_mode": self.collection_mode,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RatingRecord:
        found = str(data.get("schema_version"))
        if found != SCHEMA_VERSION:
            raise UnsupportedSchemaVersionError(found=found)
        return cls(
            id=str(data["id"]),
            session_id=str(data["session_id"]),
            participant_hash=str(data["participant_hash"]),
            rater_group=(
                str(data["rater_group"]) if data.get("rater_group") is not None else None
            ),
            trial_id=str(data["trial_id"]),
            stimulus_id=str(data["stimulus_id"]),
            trial_kind=str(data["trial_kind"]),  # type: ignore[arg-type]
            perceived_gender=str(data["perceived_gender"]),  # type: ignore[arg-type]
            confidence=int(data["confidence"]),
            reaction_time_ms=(
                int(data["reaction_time_ms"])
                if data.get("reaction_time_ms") is not None
                else None
            ),
            collection_mode=_validate_collection_mode(
                str(data.get("collection_mode", "research"))
            ),
            created_at=str(data["created_at"]),
            schema_version=found,
        )


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _validate_id(value: str, *, field_name: str) -> str:
    value = str(value).strip()
    if not _ID_RE.fullmatch(value):
        raise StimulusManifestError(
            f"{field_name} must start with an ASCII letter or digit and contain "
            "only letters, digits, dot, underscore, or hyphen"
        )
    return value


def _validate_rating_response(value: str) -> RatingResponse:
    if value not in RATING_RESPONSES:
        raise ValueError(
            "perceived_gender must be one of: "
            + ", ".join(sorted(RATING_RESPONSES))
        )
    return value  # type: ignore[return-value]


def _validate_rater_group(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    if value not in RATER_GROUPS:
        raise ValueError(
            "rater_group must be one of: " + ", ".join(sorted(RATER_GROUPS))
        )
    return value


def _validate_collection_mode(value: str) -> CollectionMode:
    value = value.strip()
    if value not in COLLECTION_MODES:
        raise ValueError(
            "collection_mode must be one of: " + ", ".join(sorted(COLLECTION_MODES))
        )
    return value  # type: ignore[return-value]


def _validate_metadata_key(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    if not _METADATA_KEY_RE.fullmatch(value):
        raise ValueError(
            "balance_by_metadata_key must contain only letters, digits, dot, "
            "underscore, or hyphen"
        )
    return value


def _hash_participant_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    try:
        tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise


def _resolve_manifest_audio_path(root: Path, raw_path: str) -> Path:
    relative_path = Path(str(raw_path))
    if relative_path.is_absolute():
        raise StimulusManifestError("stimulus audio_path must be relative")
    audio_path = (root / relative_path).resolve()
    if not audio_path.is_relative_to(root.resolve()):
        raise StimulusManifestError("stimulus audio_path must stay under the manifest root")
    if not audio_path.exists() or not audio_path.is_file():
        raise StimulusManifestError(f"stimulus audio file is missing: {raw_path}")
    return audio_path


def randomize_trials(
    stimuli: list[ListeningStimulus],
    *,
    seed: str,
) -> list[ListeningStimulus]:
    """Return a blinded test order with calibration first and checks interleaved."""
    rng = random.Random(seed)
    calibration = [stimulus for stimulus in stimuli if stimulus.kind == "calibration"]
    ratings = [stimulus for stimulus in stimuli if stimulus.kind == "rating"]
    attention = [stimulus for stimulus in stimuli if stimulus.kind == "attention_check"]
    rng.shuffle(calibration)
    rng.shuffle(ratings)
    rng.shuffle(attention)

    main: list[ListeningStimulus] = []
    if attention and ratings:
        check_every = max(1, len(ratings) // (len(attention) + 1))
        checks = list(attention)
        for idx, stimulus in enumerate(ratings, start=1):
            main.append(stimulus)
            if checks and idx % check_every == 0:
                main.append(checks.pop(0))
        main.extend(checks)
    else:
        main.extend(ratings)
        main.extend(attention)

    return [*calibration, *main]


def select_balanced_rating_stimuli(
    stimuli: list[ListeningStimulus],
    *,
    seed: str,
    max_rating_trials: int | None = None,
    balance_by_metadata_key: str | None = None,
) -> list[ListeningStimulus]:
    """Limit rating trials while balancing across a manifest metadata bucket.

    Calibration and attention-check stimuli are always retained. The limit only
    applies to ordinary rating stimuli, letting community sessions stay short
    without biasing toward whichever speaker bucket happens to appear first in
    the manifest.
    """
    if max_rating_trials is None:
        return list(stimuli)
    if max_rating_trials < 1:
        raise ValueError("max_rating_trials must be positive")

    calibration = [stimulus for stimulus in stimuli if stimulus.kind == "calibration"]
    ratings = [stimulus for stimulus in stimuli if stimulus.kind == "rating"]
    attention = [stimulus for stimulus in stimuli if stimulus.kind == "attention_check"]
    if len(ratings) <= max_rating_trials:
        return list(stimuli)

    rng = random.Random(f"{seed}:balanced")
    if balance_by_metadata_key is None:
        shuffled_ratings = list(ratings)
        rng.shuffle(shuffled_ratings)
        return [*calibration, *shuffled_ratings[:max_rating_trials], *attention]

    buckets: dict[str, list[ListeningStimulus]] = {}
    for stimulus in ratings:
        raw_bucket = stimulus.metadata.get(balance_by_metadata_key, "unspecified")
        bucket = str(raw_bucket).strip() or "unspecified"
        buckets.setdefault(bucket, []).append(stimulus)
    bucket_names = list(buckets)
    rng.shuffle(bucket_names)
    for bucket_stimuli in buckets.values():
        rng.shuffle(bucket_stimuli)

    selected: list[ListeningStimulus] = []
    while len(selected) < max_rating_trials and any(buckets[name] for name in bucket_names):
        for name in bucket_names:
            if len(selected) >= max_rating_trials:
                break
            if buckets[name]:
                selected.append(buckets[name].pop(0))
    return [*calibration, *selected, *attention]


class ListeningTestStore:
    """Plain-file local storage for listening-test sessions and ratings."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or DEFAULT_ROOT
        self.sessions_dir = self.root / "sessions"
        self.manifest_path = self.root / MANIFEST_FILENAME
        self.ratings_path = self.root / RATINGS_FILENAME
        self.root.mkdir(parents=True, exist_ok=True)
        self.sessions_dir.mkdir(parents=True, exist_ok=True)

    def load_stimuli(self) -> list[ListeningStimulus]:
        if not self.manifest_path.exists():
            return []
        try:
            payload = json.loads(self.manifest_path.read_text())
        except (OSError, json.JSONDecodeError) as exc:
            raise StimulusManifestError("stimulus manifest is not readable JSON") from exc

        found = str(payload.get("schema_version"))
        if found != MANIFEST_SCHEMA_VERSION:
            raise UnsupportedSchemaVersionError(
                found=found,
                expected=MANIFEST_SCHEMA_VERSION,
            )
        raw_stimuli = payload.get("stimuli")
        if not isinstance(raw_stimuli, list):
            raise StimulusManifestError("stimulus manifest must contain a stimuli list")

        stimuli: list[ListeningStimulus] = []
        seen_ids: set[str] = set()
        for idx, raw in enumerate(raw_stimuli):
            if not isinstance(raw, dict):
                raise StimulusManifestError(f"stimulus entry {idx} must be an object")
            stimulus_id = _validate_id(str(raw.get("id", "")), field_name="stimulus id")
            if stimulus_id in seen_ids:
                raise StimulusManifestError(f"duplicate stimulus id: {stimulus_id}")
            seen_ids.add(stimulus_id)
            audio_path = _resolve_manifest_audio_path(
                self.root,
                str(raw.get("audio_path", "")),
            )
            attention_raw = raw.get("attention_check")
            expected: RatingResponse | None = None
            if attention_raw is not None:
                if not isinstance(attention_raw, dict):
                    raise StimulusManifestError("attention_check must be an object")
                expected = _validate_rating_response(
                    str(attention_raw.get("expected_response", ""))
                )
            metadata = raw.get("metadata") or {}
            if not isinstance(metadata, dict):
                raise StimulusManifestError("stimulus metadata must be an object")
            stimuli.append(
                ListeningStimulus(
                    id=stimulus_id,
                    audio_path=audio_path,
                    calibration=bool(raw.get("calibration", False)),
                    attention_expected_response=expected,
                    metadata=dict(metadata),
                )
            )
        return stimuli

    def stimulus_summary(self) -> dict[str, int]:
        stimuli = self.load_stimuli()
        return {
            "stimulus_count": len(stimuli),
            "rating_count": sum(1 for stimulus in stimuli if stimulus.kind == "rating"),
            "calibration_count": sum(
                1 for stimulus in stimuli if stimulus.kind == "calibration"
            ),
            "attention_check_count": sum(
                1 for stimulus in stimuli if stimulus.kind == "attention_check"
            ),
        }

    def _session_path(self, session_id: str) -> Path:
        return self.sessions_dir / f"{_validate_id(session_id, field_name='session id')}.json"

    def create_session(
        self,
        *,
        consent_version: str,
        rater_group: str | None = None,
        participant_token: str | None = None,
        randomization_seed: str | None = None,
        collection_mode: CollectionMode = "research",
        max_rating_trials: int | None = None,
        balance_by_metadata_key: str | None = None,
        max_sessions_per_day: int | None = None,
    ) -> ListeningSession:
        stimuli = self.load_stimuli()
        if not stimuli:
            raise StimulusManifestError(
                f"No listening-test stimuli are configured at {self.manifest_path}",
                reason="no_stimuli",
            )
        collection_mode = _validate_collection_mode(collection_mode)
        balance_by_metadata_key = _validate_metadata_key(balance_by_metadata_key)
        if max_rating_trials is not None and max_rating_trials < 1:
            raise ValueError("max_rating_trials must be positive")
        if max_sessions_per_day is not None and max_sessions_per_day < 1:
            raise ValueError("max_sessions_per_day must be positive")

        seed = randomization_seed or secrets.token_hex(16)
        session_id = secrets.token_hex(8)
        participant_hash = _hash_participant_token(
            participant_token or secrets.token_urlsafe(32)
        )
        if max_sessions_per_day is not None:
            self._enforce_session_rate_limit(
                participant_hash=participant_hash,
                collection_mode=collection_mode,
                max_sessions_per_day=max_sessions_per_day,
            )
        selected_stimuli = select_balanced_rating_stimuli(
            stimuli,
            seed=seed,
            max_rating_trials=max_rating_trials,
            balance_by_metadata_key=balance_by_metadata_key,
        )
        ordered = randomize_trials(selected_stimuli, seed=seed)
        trials = tuple(
            SessionTrial(
                id=f"trial-{position:03d}-{secrets.token_hex(3)}",
                position=position,
                stimulus_id=stimulus.id,
                kind=stimulus.kind,
            )
            for position, stimulus in enumerate(ordered, start=1)
        )
        session = ListeningSession(
            id=session_id,
            participant_hash=participant_hash,
            consent_version=consent_version,
            rater_group=_validate_rater_group(rater_group),
            created_at=_now_iso(),
            randomization_seed=seed,
            trials=trials,
            collection_mode=collection_mode,
            max_rating_trials=max_rating_trials,
            balance_by_metadata_key=balance_by_metadata_key,
        )
        _write_json_atomic(self._session_path(session.id), session.to_dict())
        return session

    def _enforce_session_rate_limit(
        self,
        *,
        participant_hash: str,
        collection_mode: CollectionMode,
        max_sessions_per_day: int,
    ) -> None:
        today = datetime.now(UTC).date()
        count = 0
        for path in self.sessions_dir.glob("*.json"):
            try:
                session = ListeningSession.from_dict(json.loads(path.read_text()))
                created_at = datetime.fromisoformat(session.created_at)
            except (
                OSError,
                json.JSONDecodeError,
                UnsupportedSchemaVersionError,
                ValueError,
            ) as exc:
                logger.warning(
                    "Skipping malformed listening-test session %s while enforcing "
                    "local rate limits.",
                    path,
                    exc_info=exc,
                )
                continue
            if (
                session.participant_hash == participant_hash
                and session.collection_mode == collection_mode
                and created_at.date() == today
            ):
                count += 1
        if count >= max_sessions_per_day:
            raise SessionRateLimitError(
                "This participant has already started today's validation task."
            )

    def get_session(self, session_id: str) -> ListeningSession:
        path = self._session_path(session_id)
        if not path.exists():
            raise SessionNotFoundError(f"no listening-test session {session_id!r}")
        try:
            return ListeningSession.from_dict(json.loads(path.read_text()))
        except json.JSONDecodeError as exc:
            raise StimulusManifestError("session JSON is malformed") from exc

    def _write_session(self, session: ListeningSession) -> None:
        _write_json_atomic(self._session_path(session.id), session.to_dict())

    def get_trial(self, session_id: str, trial_id: str) -> SessionTrial:
        session = self.get_session(session_id)
        for trial in session.trials:
            if trial.id == trial_id:
                return trial
        raise TrialNotFoundError(f"trial {trial_id!r} is not part of session {session_id!r}")

    def audio_path_for_trial(self, session_id: str, trial_id: str) -> Path:
        trial = self.get_trial(session_id, trial_id)
        stimuli_by_id = {stimulus.id: stimulus for stimulus in self.load_stimuli()}
        stimulus = stimuli_by_id.get(trial.stimulus_id)
        if stimulus is None:
            raise StimulusManifestError(
                f"stimulus {trial.stimulus_id!r} is no longer configured"
            )
        return stimulus.audio_path

    def record_rating(
        self,
        *,
        session_id: str,
        trial_id: str,
        perceived_gender: RatingResponse,
        confidence: int,
        reaction_time_ms: int | None = None,
    ) -> RatingRecord:
        if not 1 <= confidence <= 5:
            raise ValueError("confidence must be between 1 and 5")
        session = self.get_session(session_id)
        if session.attention_failures:
            raise AttentionCheckFailedError(
                "Session failed an integrity check and is excluded."
            )
        if trial_id in session.rated_trial_ids:
            raise DuplicateRatingError(f"trial {trial_id!r} is already rated")
        trial = next((item for item in session.trials if item.id == trial_id), None)
        if trial is None:
            raise TrialNotFoundError(
                f"trial {trial_id!r} is not part of session {session_id!r}"
            )
        stimuli_by_id = {stimulus.id: stimulus for stimulus in self.load_stimuli()}
        stimulus = stimuli_by_id.get(trial.stimulus_id)
        if stimulus is None:
            raise StimulusManifestError(
                f"stimulus {trial.stimulus_id!r} is no longer configured"
            )
        response = _validate_rating_response(perceived_gender)
        if (
            stimulus.attention_expected_response is not None
            and response != stimulus.attention_expected_response
        ):
            failed = replace(
                session,
                attention_failures=(*session.attention_failures, trial.id),
            )
            self._write_session(failed)
            raise AttentionCheckFailedError(
                "Integrity check failed; this listening-test session is excluded."
            )

        record = RatingRecord(
            id=secrets.token_hex(12),
            session_id=session.id,
            participant_hash=session.participant_hash,
            rater_group=session.rater_group,
            trial_id=trial.id,
            stimulus_id=stimulus.id,
            trial_kind=trial.kind,
            perceived_gender=response,
            confidence=confidence,
            reaction_time_ms=reaction_time_ms,
            collection_mode=session.collection_mode,
            created_at=_now_iso(),
        )
        self.ratings_path.parent.mkdir(parents=True, exist_ok=True)
        with self.ratings_path.open("a") as handle:
            handle.write(json.dumps(record.to_dict(), sort_keys=True) + "\n")

        rated_trial_ids = (*session.rated_trial_ids, trial.id)
        completed_at = (
            _now_iso() if len(rated_trial_ids) == len(session.trials) else None
        )
        self._write_session(
            replace(
                session,
                rated_trial_ids=rated_trial_ids,
                completed_at=completed_at,
            )
        )
        return record

    def list_ratings(self) -> list[RatingRecord]:
        if not self.ratings_path.exists():
            return []
        records: list[RatingRecord] = []
        for line in self.ratings_path.read_text().splitlines():
            if not line.strip():
                continue
            records.append(RatingRecord.from_dict(json.loads(line)))
        return records


__all__ = [
    "COLLECTION_MODES",
    "DEFAULT_COMMUNITY_BALANCE_METADATA_KEY",
    "DEFAULT_COMMUNITY_MAX_RATING_TRIALS",
    "DEFAULT_COMMUNITY_SESSIONS_PER_DAY",
    "DEFAULT_CONSENT_VERSION",
    "MANIFEST_FILENAME",
    "RATER_GROUPS",
    "RATINGS_FILENAME",
    "RATING_RESPONSES",
    "SCHEMA_VERSION",
    "AttentionCheckFailedError",
    "DuplicateRatingError",
    "ListeningSession",
    "ListeningStimulus",
    "ListeningTestStore",
    "RatingRecord",
    "SessionNotFoundError",
    "SessionRateLimitError",
    "SessionTrial",
    "StimulusManifestError",
    "TrialNotFoundError",
    "UnsupportedSchemaVersionError",
    "randomize_trials",
    "select_balanced_rating_stimuli",
]
