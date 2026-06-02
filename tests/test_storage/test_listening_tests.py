from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from vocal_analyzer.storage.listening_tests import (
    DEFAULT_COMMUNITY_BALANCE_METADATA_KEY,
    DEFAULT_CONSENT_VERSION,
    ListeningStimulus,
    ListeningTestStore,
    SessionRateLimitError,
    StimulusManifestError,
    randomize_trials,
    select_balanced_rating_stimuli,
)


def _write_manifest(root: Path) -> None:
    stimuli_dir = root / "stimuli"
    stimuli_dir.mkdir(parents=True)
    for name in ("calibration", "voice-a", "voice-b", "attention"):
        (stimuli_dir / f"{name}.wav").write_bytes(name.encode())
    (root / "stimuli.v1.json").write_text(
        json.dumps(
            {
                "schema_version": "1",
                "stimuli": [
                    {
                        "id": "calibration",
                        "audio_path": "stimuli/calibration.wav",
                        "calibration": True,
                    },
                    {"id": "voice-a", "audio_path": "stimuli/voice-a.wav"},
                    {"id": "voice-b", "audio_path": "stimuli/voice-b.wav"},
                    {
                        "id": "attention",
                        "audio_path": "stimuli/attention.wav",
                        "attention_check": {"expected_response": "masculine"},
                    },
                ],
            }
        )
    )


def test_randomize_trials_keeps_calibration_first_and_interleaves_checks() -> None:
    stimuli = [
        ListeningStimulus(id="cal", audio_path=Path("cal.wav"), calibration=True),
        ListeningStimulus(id="a", audio_path=Path("a.wav")),
        ListeningStimulus(id="b", audio_path=Path("b.wav")),
        ListeningStimulus(id="c", audio_path=Path("c.wav")),
        ListeningStimulus(
            id="check",
            audio_path=Path("check.wav"),
            attention_expected_response="masculine",
        ),
    ]

    ordered = randomize_trials(stimuli, seed="alpha")

    assert ordered[0].id == "cal"
    assert {stimulus.id for stimulus in ordered[1:]} == {"a", "b", "c", "check"}
    assert ordered[1].id != "a"
    assert ordered[-1].id != "check"


def test_listening_store_writes_schema_versioned_anonymized_session_and_rating(
    tmp_path: Path,
) -> None:
    _write_manifest(tmp_path)
    store = ListeningTestStore(tmp_path)

    session = store.create_session(
        consent_version=DEFAULT_CONSENT_VERSION,
        rater_group="trans",
        participant_token="participant-token",
        randomization_seed="alpha",
    )
    rating_trial = next(trial for trial in session.trials if trial.kind == "rating")
    record = store.record_rating(
        session_id=session.id,
        trial_id=rating_trial.id,
        perceived_gender="androgynous",
        confidence=4,
        reaction_time_ms=1200,
    )

    session_payload_text = (tmp_path / "sessions" / f"{session.id}.json").read_text()
    session_payload = json.loads(session_payload_text)
    rating_payload = json.loads((tmp_path / "ratings.v1.jsonl").read_text())

    assert session_payload["schema_version"] == "1"
    assert session_payload["participant_hash"] == hashlib.sha256(
        b"participant-token"
    ).hexdigest()
    assert "participant-token" not in session_payload_text
    assert rating_payload["schema_version"] == "1"
    assert rating_payload["id"] == record.id
    assert rating_payload["rater_group"] == "trans"
    assert rating_payload["trial_kind"] == "rating"
    assert "audio_path" not in rating_payload


def test_listening_store_rejects_manifest_paths_outside_root(tmp_path: Path) -> None:
    (tmp_path / "stimuli.v1.json").write_text(
        json.dumps(
            {
                "schema_version": "1",
                "stimuli": [
                    {"id": "bad", "audio_path": "../outside.wav"},
                ],
            }
        )
    )
    store = ListeningTestStore(tmp_path)

    with pytest.raises(StimulusManifestError, match="stay under"):
        store.load_stimuli()


def test_select_balanced_rating_stimuli_limits_rating_trials_by_bucket() -> None:
    stimuli = [
        ListeningStimulus(id="cal", audio_path=Path("cal.wav"), calibration=True),
        ListeningStimulus(
            id="low-1",
            audio_path=Path("low-1.wav"),
            metadata={"sampling_bucket": "low"},
        ),
        ListeningStimulus(
            id="low-2",
            audio_path=Path("low-2.wav"),
            metadata={"sampling_bucket": "low"},
        ),
        ListeningStimulus(
            id="high-1",
            audio_path=Path("high-1.wav"),
            metadata={"sampling_bucket": "high"},
        ),
        ListeningStimulus(
            id="high-2",
            audio_path=Path("high-2.wav"),
            metadata={"sampling_bucket": "high"},
        ),
        ListeningStimulus(
            id="check",
            audio_path=Path("check.wav"),
            attention_expected_response="masculine",
        ),
    ]

    selected = select_balanced_rating_stimuli(
        stimuli,
        seed="alpha",
        max_rating_trials=2,
        balance_by_metadata_key=DEFAULT_COMMUNITY_BALANCE_METADATA_KEY,
    )

    assert [stimulus.id for stimulus in selected if stimulus.kind == "calibration"] == [
        "cal"
    ]
    assert [stimulus.id for stimulus in selected if stimulus.kind == "attention_check"] == [
        "check"
    ]
    selected_buckets = [
        stimulus.metadata["sampling_bucket"]
        for stimulus in selected
        if stimulus.kind == "rating"
    ]
    assert sorted(selected_buckets) == ["high", "low"]


def test_select_balanced_rating_stimuli_handles_missing_and_uneven_buckets() -> None:
    stimuli = [
        ListeningStimulus(
            id="low-1",
            audio_path=Path("low-1.wav"),
            metadata={"sampling_bucket": "low"},
        ),
        ListeningStimulus(
            id="low-2",
            audio_path=Path("low-2.wav"),
            metadata={"sampling_bucket": "low"},
        ),
        ListeningStimulus(
            id="low-3",
            audio_path=Path("low-3.wav"),
            metadata={"sampling_bucket": "low"},
        ),
        ListeningStimulus(id="missing", audio_path=Path("missing.wav")),
        ListeningStimulus(
            id="blank",
            audio_path=Path("blank.wav"),
            metadata={"sampling_bucket": " "},
        ),
        ListeningStimulus(
            id="high-1",
            audio_path=Path("high-1.wav"),
            metadata={"sampling_bucket": "high"},
        ),
    ]

    first = select_balanced_rating_stimuli(
        stimuli,
        seed="alpha",
        max_rating_trials=4,
        balance_by_metadata_key=DEFAULT_COMMUNITY_BALANCE_METADATA_KEY,
    )
    second = select_balanced_rating_stimuli(
        stimuli,
        seed="alpha",
        max_rating_trials=4,
        balance_by_metadata_key=DEFAULT_COMMUNITY_BALANCE_METADATA_KEY,
    )

    first_ids = [stimulus.id for stimulus in first]
    assert first_ids == [stimulus.id for stimulus in second]
    assert len(first_ids) == 4
    assert "high-1" in first_ids
    assert any(stimulus.id in {"missing", "blank"} for stimulus in first)


def test_select_balanced_rating_stimuli_keeps_all_ratings_when_limit_exceeds_available() -> None:
    stimuli = [
        ListeningStimulus(id="cal", audio_path=Path("cal.wav"), calibration=True),
        ListeningStimulus(id="a", audio_path=Path("a.wav")),
        ListeningStimulus(id="b", audio_path=Path("b.wav")),
        ListeningStimulus(
            id="check",
            audio_path=Path("check.wav"),
            attention_expected_response="masculine",
        ),
    ]

    selected = select_balanced_rating_stimuli(
        stimuli,
        seed="alpha",
        max_rating_trials=10,
        balance_by_metadata_key=DEFAULT_COMMUNITY_BALANCE_METADATA_KEY,
    )

    assert selected == stimuli


def test_community_session_is_rate_limited_and_records_collection_mode(
    tmp_path: Path,
) -> None:
    _write_manifest(tmp_path)
    store = ListeningTestStore(tmp_path)

    session = store.create_session(
        consent_version=DEFAULT_CONSENT_VERSION,
        rater_group="trans",
        participant_token="participant-token",
        randomization_seed="alpha",
        collection_mode="community_validation",
        max_rating_trials=1,
        balance_by_metadata_key=DEFAULT_COMMUNITY_BALANCE_METADATA_KEY,
        max_sessions_per_day=1,
    )
    rating_trial = next(trial for trial in session.trials if trial.kind == "rating")
    record = store.record_rating(
        session_id=session.id,
        trial_id=rating_trial.id,
        perceived_gender="androgynous",
        confidence=4,
    )

    assert session.collection_mode == "community_validation"
    assert session.max_rating_trials == 1
    assert record.collection_mode == "community_validation"
    assert len([trial for trial in session.trials if trial.kind == "rating"]) == 1
    with pytest.raises(SessionRateLimitError):
        store.create_session(
            consent_version=DEFAULT_CONSENT_VERSION,
            participant_token="participant-token",
            collection_mode="community_validation",
            max_sessions_per_day=1,
        )


def test_community_rate_limit_isolated_by_collection_mode(tmp_path: Path) -> None:
    _write_manifest(tmp_path)
    store = ListeningTestStore(tmp_path)

    research = store.create_session(
        consent_version=DEFAULT_CONSENT_VERSION,
        participant_token="participant-token",
        collection_mode="research",
    )
    community = store.create_session(
        consent_version=DEFAULT_CONSENT_VERSION,
        participant_token="participant-token",
        collection_mode="community_validation",
        max_sessions_per_day=1,
    )

    assert research.collection_mode == "research"
    assert community.collection_mode == "community_validation"


def test_rate_limit_scan_skips_future_session_schema(tmp_path: Path) -> None:
    _write_manifest(tmp_path)
    store = ListeningTestStore(tmp_path)
    future_session_path = store.sessions_dir / "future.json"
    future_session_path.write_text(
        json.dumps(
            {
                "schema_version": "2",
                "id": "future",
                "participant_hash": "hash",
                "consent_version": DEFAULT_CONSENT_VERSION,
                "rater_group": None,
                "created_at": "2026-06-02T00:00:00+00:00",
                "randomization_seed": "seed",
                "trials": [],
            }
        )
    )

    session = store.create_session(
        consent_version=DEFAULT_CONSENT_VERSION,
        participant_token="participant-token",
        collection_mode="community_validation",
        max_sessions_per_day=1,
    )

    assert session.collection_mode == "community_validation"


def test_rate_limit_scan_logs_skipped_malformed_session(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _write_manifest(tmp_path)
    store = ListeningTestStore(tmp_path)
    (store.sessions_dir / "malformed.json").write_text("{not-json}\n")

    session = store.create_session(
        consent_version=DEFAULT_CONSENT_VERSION,
        participant_token="participant-token",
        collection_mode="community_validation",
        max_sessions_per_day=1,
    )

    assert session.collection_mode == "community_validation"
    assert "Skipping malformed listening-test session" in caplog.text
