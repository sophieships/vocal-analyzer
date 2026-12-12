"""Shared native/browser report contracts."""

import hashlib
import json
import logging
import os
import subprocess
import sys
from unittest.mock import Mock

import numpy as np
import pytest

from vocal_analyzer import pipeline
from vocal_analyzer.engine.analyzer import AnalysisConfig
from vocal_analyzer.engine.neural.manifest import WESPEAKER_VOXCELEB_RESNET34_MANIFEST
from vocal_analyzer.installed_runtime import runtime_descriptor
from vocal_analyzer.models.profiles import (
    BandOverride,
    profile_for,
    resolve_goal_profile,
)
from vocal_analyzer.models.timeline import (
    AlignedVowelSegment,
    AlignmentData,
    PhoneSegment,
    SegmentLayerStatus,
    WordSegment,
)
from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment
from vocal_analyzer.summaries.presentation import present_metrics


def _inputs(config):
    return dict(
        config=config,
        profile=resolve_goal_profile(
            profile_for(config.goal_profile),
            {"pitch": BandOverride(low=160, high=250)},
            show_classification=True,
        ),
        show_classification=False,
        analysis_settings={},
        capabilities=pipeline.PipelineCapabilities(),
    )


def test_pipeline_import_and_execution_without_native_dependencies(tmp_path):
    script = """
import importlib.abc
import sys
class BlockNative(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.startswith(('vocal_analyzer.storage', 'vocal_analyzer.cli',
            'vocal_analyzer.web', 'vocal_analyzer.native_inference',
            'onnxruntime', 'faster_whisper', 'platformdirs')):
            raise AssertionError(fullname)
sys.meta_path.insert(0, BlockNative())
import numpy as np
import parselmouth
from vocal_analyzer.pipeline import run_analysis_pipeline, PipelineCapabilities
from vocal_analyzer.engine.analyzer import AnalysisConfig
from vocal_analyzer.models.profiles import profile_for
sound = parselmouth.Sound(.3 * np.sin(2*np.pi*200*np.arange(24000)/16000), 16000)
result = run_analysis_pipeline(sound, config=AnalysisConfig(),
    profile=profile_for('feminine_reference'), show_classification=True,
    analysis_settings={}, capabilities=PipelineCapabilities()).report
assert result['analysis']['pitch']['median'] > 190
assert result['analysis'].get('voice_quality_perception') is None
assert result['metric_evidence']['voice_quality_perception']['reasons'] == ['incompatible_model']
"""
    env = dict(
        os.environ,
        VOCAL_ANALYZER_DATA_DIR=str(tmp_path / "data"),
        VOCAL_ANALYZER_CONFIG_DIR=str(tmp_path / "config"),
    )
    completed = subprocess.run(
        [sys.executable, "-c", script], env=env, capture_output=True, text=True
    )
    assert completed.returncode == 0, completed.stderr


def test_native_adapter_and_direct_pipeline_return_same_complete_report(
    monkeypatch, sine_200hz, tmp_path
):
    from vocal_analyzer.config import UserConfig
    from vocal_analyzer.engine.transcription import WhisperNotAvailableError
    from vocal_analyzer.pipeline import analysis_settings_payload
    from vocal_analyzer.storage.job_rows import Job
    from vocal_analyzer.storage.jobs import JobStore
    from vocal_analyzer.web import analysis_runtime as runtime
    from vocal_analyzer.web.analysis_workers import AnalysisResources

    config = AnalysisConfig()
    monkeypatch.setattr(runtime, "load_audio", lambda _: sine_200hz)
    monkeypatch.setattr(runtime, "load_config", lambda: UserConfig(show_classification=False))
    monkeypatch.setattr(
        "vocal_analyzer.web.results_view._preference_overrides",
        lambda: {"pitch": BandOverride(low=160, high=250)},
    )
    monkeypatch.setattr(
        runtime, "try_compute_speaker_embedding", lambda *_: (None, "model_not_downloaded")
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.transcription.transcribe_audio",
        Mock(side_effect=WhisperNotAvailableError()),
    )
    audio = tmp_path / "fixture.wav"
    audio.write_bytes(b"stored upload bytes")
    store = JobStore(tmp_path / "data")
    store.create(Job.new(id="fixture"))
    with AnalysisResources(store, executor=None).bind():
        runtime._run_analysis("fixture", audio, config, "small", "auto", attempt=0)
    job = store.get("fixture")
    assert job.status == "done"
    native = job.result
    inputs = _inputs(config)
    inputs["analysis_settings"] = analysis_settings_payload(config, model="small", backend="auto")
    direct = pipeline.run_analysis_pipeline(
        sine_200hz,
        **inputs,
        transcript_status={
            "state": "unavailable",
            "message": "Transcription unavailable for this recording.",
        },
        provenance=pipeline.ProvenanceInput(
            runtime=runtime_descriptor(),
            input_sha256=hashlib.sha256(b"stored upload bytes").hexdigest(),
            profile_overrides={"pitch": BandOverride(low=160, high=250)},
        ),
    ).report
    native["analysis"].pop("timestamp")
    direct["analysis"].pop("timestamp")
    assert json.dumps(native, sort_keys=True, allow_nan=False) == json.dumps(
        direct,
        sort_keys=True,
        allow_nan=False,
    )
    assert native["timeline"]["pitch_contour"]
    # The default config runs the formant-ceiling search, which versions resonance.
    assert native["method_versions"] == {
        "f0": "2",
        "formant_dispersion": "5",
        "resonance_scale": "3",
        "pitch_expressiveness": "2",
    }
    assert next(m for m in native["metrics"] if m["key"] == "f0")["classification"]


def test_supplied_inference_uses_shared_calculations(monkeypatch, sine_200hz):
    config = AnalysisConfig(
        sibilant_method="word_gated",
        speaker_similarity_method="cosine",
        speaker_reference_name="reference",
    )
    transcript = TranscriptResult("see", [TranscriptSegment("see", 0.1, 1.0)], "fixture", [])
    alignment = AlignmentData(
        backend_name="mfa",
        requested_backend="mfa",
        language="en",
        word_status=SegmentLayerStatus(state="available", reason="forced_alignment"),
        word_segments=[WordSegment(text="see", start=0.1, end=1.0)],
        vowel_status=SegmentLayerStatus(state="available", reason="forced_alignment"),
        vowel_segments=[
            AlignedVowelSegment(label="IY", start=0.3, end=0.6, vowel_class="close-front")
        ],
        phone_status=SegmentLayerStatus(state="available", reason="forced_alignment"),
        phone_segments=[PhoneSegment(label="S", start=0.1, end=0.3)],
    )
    manifest = WESPEAKER_VOXCELEB_RESNET34_MANIFEST
    embedding = (np.array([0.6, 0.8]), manifest.name, manifest.version)
    analyze = Mock(wraps=pipeline.analyze_workspace)
    monkeypatch.setattr(pipeline, "analyze_workspace", analyze)
    report = pipeline.run_analysis_pipeline(
        sine_200hz,
        **_inputs(config),
        transcript=transcript,
        alignment=alignment,
        speaker_embedding=embedding,
        reference_embedding=embedding,
    ).report
    assert analyze.call_args.kwargs["aligned_phone_segments"] == alignment.phone_segments
    assert analyze.call_args.kwargs["aligned_vowel_segments"] == alignment.vowel_segments
    assert analyze.call_args.kwargs["transcript_segments"] == transcript.segments
    assert report["analysis"]["speaker_similarity"]["cosine_similarity"] == 1
    assert report["transcript"]["vowel_formants"]
    assert report["timeline"]["phone_segments"] == report["alignment"]["phone_segments"]


def test_report_marks_the_voiced_stretch_without_words(sine_200hz):
    def spans(words):
        transcript = TranscriptResult("", words, "fixture", [])
        report = pipeline.run_analysis_pipeline(
            sine_200hz,
            **_inputs(AnalysisConfig()),
            transcript=transcript,
        ).report
        return report["transcript"]["non_speech_spans"]

    # The 3 s sine is voiced from start to end.
    [span] = spans([])
    assert span["start"] < 0.1
    assert span["end"] > 2.9
    assert spans([TranscriptSegment("see", 0.1, 1.0)]) == []


def test_checkpoint_cancels_before_workspace(monkeypatch, sine_200hz):
    prepare = Mock()
    monkeypatch.setattr(pipeline, "prepare_analysis_workspace", prepare)
    with pytest.raises(pipeline.PipelineCancelledError):
        pipeline.run_analysis_pipeline(
            sine_200hz,
            **_inputs(AnalysisConfig()),
            checkpoint=Mock(side_effect=pipeline.PipelineCancelledError()),
        )
    prepare.assert_not_called()


def test_presentation_resolves_leaf_and_dotted_method_versions(sine_200hz):
    from vocal_analyzer.models.results import AnalysisResult

    report = pipeline.run_analysis_pipeline(sine_200hz, **_inputs(AnalysisConfig())).report
    sample_result = AnalysisResult.from_dict(report["analysis"])
    sample_result.analysis_method_version = {
        "median": "2",
        "pitch.median": "3",
        "std_dev_semitones": "5",
    }
    shown = present_metrics(sample_result, profile_for(sample_result.goal_profile))
    assert shown["method_versions"] == {
        "f0": "3",
        "formant_dispersion": "1",
        "resonance_scale": "1",
        "pitch_expressiveness": "5",
    }


def test_report_carries_band_edge_tolerances_for_pitch_and_expressiveness(sine_200hz):
    report = pipeline.run_analysis_pipeline(sine_200hz, **_inputs(AnalysisConfig())).report
    tolerances = report["band_edge_tolerances"]
    # Keyed like the targets they widen; resonance is held out until the ceiling search is
    # stable across codecs.
    assert set(tolerances) == {"pitch", "expressiveness"}
    assert set(tolerances) <= set(report["targets"])
    assert all(value > 0 for value in tolerances.values())


def test_report_carries_a_near_margin_for_every_target(sine_200hz):
    report = pipeline.run_analysis_pipeline(sine_200hz, **_inputs(AnalysisConfig())).report
    # Semitones beyond each band edge that still read "near".
    assert report["near_margins"] == {"pitch": 1.0, "resonance": 0.5, "expressiveness": 0.5}
    assert set(report["near_margins"]) == set(report["targets"])


def test_supplied_reference_of_another_size_is_unusable_and_logged(
    sine_200hz, caplog: pytest.LogCaptureFixture
):
    config = AnalysisConfig(speaker_similarity_method="cosine", speaker_reference_name="me")
    manifest = WESPEAKER_VOXCELEB_RESNET34_MANIFEST
    with caplog.at_level(logging.ERROR):
        report = pipeline.run_analysis_pipeline(
            sine_200hz,
            **_inputs(config),
            speaker_embedding=(np.ones(3), manifest.name, manifest.version),
            reference_embedding=(np.ones(2), manifest.name, manifest.version),
        ).report
    assert report["analysis"].get("speaker_similarity") is None
    assert report["metric_evidence"]["speaker_similarity"]["reasons"] == ["embedding_unusable"]
    assert "enrolled dim=2, live dim=3" in caplog.text
