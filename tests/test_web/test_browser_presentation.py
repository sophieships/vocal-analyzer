"""Check both presentation bindings against frozen Python readings and each other."""

from __future__ import annotations

import copy
import json
import lzma
import random
import subprocess
from pathlib import Path

import numpy as np
import pytest

from vocal_analyzer.models.acoustics import vtl_cm_from_dispersion
from vocal_analyzer.models.profiles import BandOverride, builtin_goal_profiles, resolve_goal_profile
from vocal_analyzer.summaries.presentation import present_report, presented_profile

SPEECH = json.loads(Path("tests/fixtures/web/speech_report.json").read_text())
OVERRIDES = [
    {},
    {"pitch": {"low": 160}, "resonance": {"high": 1200}},
    {"pitch": {"low": 250, "high": 145}, "expressiveness": {"low": 7}},
    {"pitch": {"low": None, "high": None}, "resonance": {}},
    {"pitch": {"low": 150, "high": 170}, "expressiveness": {"high": 9.75}},
]


def _reports():
    for path in sorted(Path("tests/fixtures/storage/sidecars").glob("*/*/result.json.xz")):
        with lzma.open(path) as stored:
            yield json.load(stored)
    yield SPEECH
    for length in (None, 8, 27, 0):
        report = copy.deepcopy(SPEECH)
        whole = report["analysis"]["formants"]["whole_recording"]
        whole.update(formant_dispersion_hz=0 if length == 0 else 1100, vtl_cm=length, f4_median=0)
        yield report
    rng = random.Random(1827)
    for i in range(200):
        analysis = copy.deepcopy(SPEECH["analysis"])
        pitch = analysis["pitch"]
        pitch["median"] = rng.choice([145, 165, 175, 175.5, 190.25, rng.uniform(70, 400)])
        pitch["percentage_voiced"] = rng.random()
        pitch["std_dev_semitones"] = rng.choice([None, rng.random() * 8])
        if i % 3 == 0:
            for key in ("p5_hz", "p95_hz", "iqr_hz", "pitch_dynamism_quotient"):
                pitch.pop(key)
        analysis["analysis_method_version"] = rng.choice(
            ["1", "2", {"range": "2", "pitch.median": "3", "scale": "4"}, {}]
        )
        audio = analysis["audio_info"]
        audio.update(
            sample_rate=rng.choice([8000, 16000]),
            spl_stability_db=2.5,
            effective_bandwidth_hz=3700,
            noise_floor_dbfs=-45,
        )
        formants = analysis["formants"]
        whole = formants["whole_recording"]
        dispersion = rng.choice([None, 1100, 1175, rng.uniform(800, 1450)])
        whole.update(
            formant_dispersion_hz=dispersion,
            vtl_cm=vtl_cm_from_dispersion(dispersion) if dispersion else None,
        )
        per = formants["per_vowel"]
        per["evidence"].update(segment_count=i, vowel_class_count=i % 5)
        if i % 4 == 0:
            del per["evidence"]
        analysis["formants"] = rng.choice(
            [{}, formants, whole, {"per_vowel": per}, {"whole_recording": whole}]
        )
        analysis["harmonicity"]["mean_hnr_db"] = rng.choice([None, rng.random() * 30])
        quality = analysis["voice_quality"]
        quality.update(
            preferred_metric=rng.choice([None, "h1_a3", "corrected_h1_h2", "raw_h1_h2"]),
            correction_failed=i % 3 == 0,
            jitter_local_percent=rng.random(),
            raw_h1_h2_suppressed_at_high_f0=i % 5 == 0,
        )
        if i % 5 == 0:
            quality.pop("preferred_metric")
        if i % 3 == 0:
            del analysis["voice_quality"]
            if i % 2 == 0:
                analysis["spectral_tilt"] = None
        if i % 2:
            analysis["resonance_scale"] = dict(
                scale=rng.uniform(0.8, 1.2),
                interval_low=0.75,
                interval_high=1.3,
                voiced_s=4,
                fit_rms_db=0.2,
                template_variety=2,
            )
            analysis["voice_quality_perception"] = dict(
                severity=14.25,
                roughness=15,
                breathiness=12,
                strain=11,
                uncertainty_mae=8.25,
                model_name="PVQD",
                model_version="1",
                evidence_status=rng.choice(["descriptive", "experimental", "externally_validated"]),
            )
            analysis["speaker_similarity"] = dict(
                cosine_similarity=rng.random(),
                reference_name="歌",
                embedding_model_name="A",
                embedding_model_version="1",
                reference_model_name="B",
                reference_model_version="2",
            )
        else:
            analysis.pop("sibilants")
            analysis.pop("f0_tilt_coherence")
            for key, reason in [
                ("resonance_scale", "too_little_sound_variety"),
                ("speaker_similarity", "model_not_installed"),
                ("voice_quality_perception", "low_signal_quality"),
            ]:
                analysis["metric_evidence"][key] = dict(confidence="unavailable", reasons=[reason])
        if i % 7 == 0:
            del analysis["metric_evidence"], analysis["measurement_warnings"]
        tracks = [
            [round(j * 0.00625, 4), 500, 1500, rng.choice([None, 1200, rng.uniform(2200, 3400)])]
            for j in range(i * 2)
        ]
        yield {
            "analysis": analysis,
            "timeline": {"formant_tracks": tracks},
            "summary": "stale",
            "metrics": [],
            "method_versions": {"f0": "stale"},
            "provenance": {"profile": {"key": "original"}},
        }


def browser_present(requests):
    completed = subprocess.run(
        ["node_modules/.bin/tsx", "tests/test_web/browser-presentation.ts"],
        input=json.dumps(requests, allow_nan=False),
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    return json.loads(completed.stdout)


def _installed(report, key, overrides):
    profile = resolve_goal_profile(
        builtin_goal_profiles()[key], {k: BandOverride(**v) for k, v in overrides.items()}
    )
    result = present_report(report, profile=profile, show_classification=True)
    result["presented_profile"] = presented_profile(profile)
    return json.loads(json.dumps(result))


# Frozen from Python present_report at 9985c96f4. Each case stores the input once
# and only the presentation fields of the expected response.
with lzma.open("tests/fixtures/web/presentation.json.xz") as fixture:
    GOLDEN = json.load(fixture)


@pytest.mark.parametrize(("case", "request_data", "expected"), GOLDEN, ids=[c[0] for c in GOLDEN])
def test_installed_matches_frozen_python(case, request_data, expected):
    assert _installed(*request_data) == {**request_data[0], **expected}, case


@pytest.mark.requires_node
@pytest.mark.frontend
def test_wasm_matches_frozen_python():
    readings = browser_present([request for _, request, _ in GOLDEN])
    for (case, request, expected), actual in zip(GOLDEN, readings, strict=True):
        assert actual == {**request[0], **expected}, case


@pytest.mark.requires_node
@pytest.mark.live_python
def test_lone_surrogates_in_saved_reading():
    analysis = copy.deepcopy(SPEECH["analysis"])
    analysis["audio_info"]["file_path"] = "\udcff.wav"
    analysis["measurement_warnings"] = ["Warning \ud800"]
    analysis["speaker_similarity"] = dict(
        cosine_similarity=0.75,
        reference_name="歌🎤\udcff",
        embedding_model_name="A",
        embedding_model_version="1",
        reference_model_name="B",
        reference_model_version="2",
    )
    request = [{"analysis": analysis}, "feminine_reference", {}]
    for reading in [_installed(*request), *browser_present([request])]:
        rows = {row["key"]: row for row in reading["metrics"]}
        assert rows["speaker_similarity"]["extras"]["reference_name"] == "歌🎤\ufffd"
        assert rows["warning_0"]["formatted_value"] == "Warning \ufffd"
        assert "Warning \ufffd" in reading["summary"]
        assert reading["analysis"] == analysis


def test_numpy_and_nonfinite_display_values():
    analysis = copy.deepcopy(SPEECH["analysis"])
    analysis["audio_info"]["sample_rate"] = np.int64(16000)
    analysis["pitch"].update(median=np.float32(188.5), percentage_voiced=np.nan)
    analysis["harmonicity"]["mean_hnr_db"] = np.inf
    result = present_report(
        {"analysis": analysis},
        profile=builtin_goal_profiles()["feminine_reference"],
        show_classification=True,
    )
    rows = {row["key"]: row for row in result["metrics"]}
    assert rows["sample_rate"]["formatted_value"] == "16000 Hz"
    assert rows["f0"]["formatted_value"] == "188.5 Hz"
    assert rows["percentage_voiced"]["value"] is None
    assert rows["percentage_voiced"]["formatted_value"] == "unavailable"
    assert rows["hnr_db"]["formatted_value"] == "unavailable"


@pytest.mark.requires_node
@pytest.mark.live_python
def test_browser_presentation_matches_python():
    cases = [
        [report, key, OVERRIDES[i % len(OVERRIDES)]]
        for i, report in enumerate(_reports())
        for key in builtin_goal_profiles()
    ]
    for (report, key, overrides), actual in zip(cases, browser_present(cases), strict=True):
        assert actual == _installed(report, key, overrides)


@pytest.mark.requires_node
@pytest.mark.live_python
def test_passage_presentation_matches_installed_without_inference():
    from vocal_analyzer.summaries.passage_vowels import present_vowel_baseline

    goal = "feminine_reference"

    def reading(scale=1, **fields):
        return {
            "goal_profile": goal,
            "passage_id": "standard",
            "token_count": 5,
            "formant_mode": "both",
            "optimize_formant_ceiling": False,
            "max_formant_hz": 4500,
            "method_versions": {"formants": "4", "reading_vowels": "2", "ctc_wav2vec2": "2"},
            "vowels": {
                label: [f * scale for f in (500, 1500, 2500)] for label in ("AE1", "AH0", "IY1")
            },
            **fields,
        }

    history = [
        None,
        3,
        {},
        *[
            {"id": str(i), "timestamp": f"2026-01-0{i}T00:00:00Z", "reading": row}
            for i, row in enumerate(
                [
                    reading(token_count=1),
                    reading(passage_id="other"),
                    reading(),
                    reading(1.02),
                    reading(0.98),
                ],
                1,
            )
        ],
    ]
    context = {"id": "6", "timestamp": "2026-01-06T00:00:00Z", "history": history}
    cases = [
        [{**SPEECH, "reading_vowels": r}, goal, {}, 1, context]
        for r in [
            reading(1.1),
            reading(1.04),
            reading(1.0001),
            reading(max_formant_hz=6500),
            {"vowels": None},
        ]
    ]
    for (source, *_), report in zip(cases, browser_present(cases), strict=True):
        expected = present_vowel_baseline(
            source["reading_vowels"], "6", context["timestamp"], history, goal, 1
        )
        actual = report["vowel_baseline"]
        assert report["analysis"] == source["analysis"]
        assert actual["status"] == expected["status"]
        assert actual["count"] == expected["count"]
        assert actual.get("shift_percent") == pytest.approx(expected["shift_percent"])
        assert [row["shift_percent"] for row in actual["matched"]] == pytest.approx(
            [row["shift_percent"] for row in expected["matched"]]
        )
