from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from vocal_analyzer.storage.listening_tests import (
    DEFAULT_CONSENT_VERSION,
    ListeningStimulus,
    ListeningTestStore,
    StimulusManifestError,
    randomize_trials,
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
