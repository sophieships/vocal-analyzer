"""A saved reading uses the prompt for phones and independent speech for eligibility."""

from pathlib import Path

import pytest

from vocal_analyzer.engine import ctc_alignment, pronunciation
from vocal_analyzer.engine.alignment import AlignmentResult
from vocal_analyzer.engine.analyzer import prepare_analysis_workspace
from vocal_analyzer.engine.passage_alignment import align_reading
from vocal_analyzer.models.timeline import AlignedVowelSegment, PhoneSegment
from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment
from vocal_analyzer.web import analysis_runtime
from vocal_analyzer.web.realtime_start import settings_from_start_message

WAV = Path(__file__).resolve().parents[2] / "spikes/fixtures/cmu-slt-a0001.wav"
GOAL = "feminine_reference"


def _speech(words):
    return TranscriptResult(
        " ".join(words),
        [TranscriptSegment(word, i * 0.2, (i + 1) * 0.2) for i, word in enumerate(words)],
        "base",
        [],
        "faster-whisper",
    )


@pytest.fixture
def phones(monkeypatch):
    backend = ctc_alignment.CtcWav2Vec2AlignmentBackend
    monkeypatch.setattr(backend, "is_available", lambda self: True)
    monkeypatch.setattr(pronunciation, "load_lexicon", lambda: {"we": ("W", "IY1")})
    requests = []

    def align(self, request):
        requests.append(request)
        words = _speech(request.transcript.full_text.split()).segments
        return AlignmentResult(
            "ctc_wav2vec2",
            tuple(words),
            tuple(PhoneSegment("IY1", w.start, w.end, w.text, i) for i, w in enumerate(words)),
            tuple(
                AlignedVowelSegment("IY1", w.start, w.end, w.text, stress=1, word_index=i)
                for i, w in enumerate(words)
            ),
        )

    monkeypatch.setattr(backend, "align", align)
    return requests


def test_skips_insertions_and_substitutions_cannot_supply_vowels(phones):
    spoken = _speech(["we", "sing", "extra", "blue", "now"])
    data = align_reading(WAV, spoken, "We often sing red now.", "en")
    assert phones[0].transcript.full_text == "We often sing red now."
    assert phones[0].pronunciations[0] == ("W", "IY1")
    # Forced "sing" landed on "extra". A spelling match alone is insufficient.
    assert [v.word_text for v in data.vowel_segments] == ["We", "now."]
    assert [p.word_index for p in data.phone_segments] == [0, 4]
    assert spoken.full_text == "we sing extra blue now"


def test_optional_alignment_unavailable(monkeypatch):
    monkeypatch.setattr(ctc_alignment.CtcWav2Vec2AlignmentBackend, "is_available", lambda _: False)
    for transcript in (None, _speech(["we"]), _speech([])):
        data = align_reading(WAV, transcript, "we", "en")
        assert data.vowel_status.state == data.phone_status.state == "unavailable"
        assert not data.vowel_segments


def test_saved_passage_adds_to_whole_formants(client, monkeypatch, phones):
    monkeypatch.setattr(
        "vocal_analyzer.pipeline.prepare_analysis_workspace", prepare_analysis_workspace
    )
    words = ["we"] * 10
    monkeypatch.setattr(
        analysis_runtime,
        "transcribe_for_analysis",
        lambda *a, **kw: (_speech(words), {"state": "available"}),
    )
    goal = client.put("/api/v1/config", json={"goal_profile": GOAL}).json()
    assert goal["goal_set_at"] == client.get("/api/v1/config").json()["goal_set_at"]
    prompt = " ".join(words)
    settings = settings_from_start_message({"config": {"passage_text": prompt}})
    assert settings.resolved_alignment_backend() == "ctc_wav2vec2"

    def upload(**fields):
        response = client.post(
            "/api/v1/jobs", files={"file": (WAV.name, WAV.read_bytes(), "audio/wav")}, data=fields
        )
        key = response.json()["job_id"]
        return client.get(f"/api/v1/sessions/{key}").json()["result"]

    whole = upload(formant_mode="whole")["analysis"]["formants"]
    for count in range(1, 5):
        report = upload(passage_text=prompt, formant_mode="per_vowel")
        assert report["alignment"]["backend_name"] == "ctc_wav2vec2"
        assert report["provenance"]["method_versions"]["ctc_wav2vec2"] == "2"
        assert report["reading_vowels"]["vowels"]["IY1"]
        assert report["vowel_baseline"]["count"] == min(count, 3)
        formants = report["analysis"]["formants"]
        for field in ("formant_dispersion_hz", "f1_median", "f2_median", "f3_median", "f4_median"):
            assert formants[field] == whole[field]
    assert report["vowel_baseline"]["status"] == "comparison"
    assert report["vowel_baseline"]["shift_percent"] is None
    assert upload(passage_text="Other words")["vowel_baseline"]["count"] == 3
    client.put("/api/v1/config", json={"goal_profile": "masculine_reference"})
    reset = client.put("/api/v1/config", json={"goal_profile": GOAL}).json()
    assert reset["goal_set_at"] > goal["goal_set_at"]
    assert upload(passage_text=prompt)["vowel_baseline"]["count"] == 1


@pytest.mark.parametrize("extra", [{}, {"goal_set_at": None}])
def test_same_goal_restore_keeps_the_current_date(extra):
    from vocal_analyzer.config import UserConfig
    from vocal_analyzer.web.backup_config import restored_config

    current = UserConfig(goal_profile=GOAL, goal_profile_chosen=True, goal_set_at=100)
    backup = {"goal_profile": GOAL, "goal_profile_chosen": True, **extra}
    assert restored_config(current, backup) == (current, [])
    restored, _ = restored_config(current, {**backup, "goal_set_at": 90})
    assert restored.goal_set_at == 90
