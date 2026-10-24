"""Tests for native inference: speaker similarity against an enrolled reference."""

from pathlib import Path

import numpy as np
import parselmouth
import pytest

import vocal_analyzer.native_inference as native_inference
from vocal_analyzer.engine.analyzer import AnalysisConfig


@pytest.fixture
def sine_wav(sine_200hz: parselmouth.Sound, tmp_path: Path) -> Path:
    path = tmp_path / "sine.wav"
    parselmouth.Sound(0.5 * sine_200hz.values, sine_200hz.sampling_frequency).save(
        str(path), "WAV"
    )
    return path


# ---------------------------------------------------------------------------
# Speaker-similarity gates through native inference
# ---------------------------------------------------------------------------


def _fake_enrollment(
    *,
    name: str = "my_target",
    model_name: str = "wespeaker_voxceleb_resnet34",
    model_version: str = "LM",
    artifact_sha256: str | None = (
        "7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068"
    ),
    preprocessing_id: str | None = (
        "114537c08f23d34dbf0df7b208717449af19ed6b9690fc54ff1a998312dce3d5"
    ),
):
    from vocal_analyzer.storage.enrollments import Enrollment

    return Enrollment(
        name=name,
        embedding=(0.6, 0.8) + (0.0,) * 254,
        embedding_model_name=model_name,
        embedding_model_version=model_version,
        source_path="/tmp/x.wav",
        source_sha256="sha",
        created_at="2026-04-18T00:00:00+00:00",
        artifact_sha256=artifact_sha256,
        preprocessing_id=preprocessing_id,
    )


def _wire_similarity_stubs(
    monkeypatch: pytest.MonkeyPatch,
    *,
    runtime_available: bool = True,
    model_exists: bool = True,
    enrollment=None,
    embedding: np.ndarray | None = None,
    embedding_raises: Exception | None = None,
    enrollment_raises: Exception | None = None,
) -> None:
    from vocal_analyzer.storage.enrollments import EnrollmentNotFoundError

    monkeypatch.setattr(
        native_inference.neural,
        "is_available",
        lambda: runtime_available,
    )

    class _FakeModelPath:
        def __init__(self, exists: bool) -> None:
            self._exists = exists

        def exists(self) -> bool:
            return self._exists

    monkeypatch.setattr(
        native_inference,
        "resolve_model_path",
        lambda *_a, **_kw: _FakeModelPath(model_exists),
    )

    if enrollment_raises is not None:

        def raise_enrollment(_name: str):
            raise enrollment_raises

        monkeypatch.setattr(native_inference, "load_enrollment", raise_enrollment)
    else:
        resolved = enrollment or _fake_enrollment()
        monkeypatch.setattr(
            native_inference,
            "load_enrollment",
            lambda _name: resolved,
        )

    if embedding_raises is not None:

        def raise_emb(*_a, **_kw):
            raise embedding_raises

        monkeypatch.setattr(
            native_inference,
            "compute_speaker_embedding",
            raise_emb,
        )
    else:
        vec = (
            embedding
            if embedding is not None
            else np.array(
                [0.6, 0.8] + [0.0] * 254,
                dtype=np.float32,
            )
        )
        monkeypatch.setattr(
            native_inference,
            "compute_speaker_embedding",
            lambda *_a, **_kw: (vec, "wespeaker_voxceleb_resnet34", "LM"),
        )

    # Marker imports to avoid "unused" lints on the error types.
    _ = EnrollmentNotFoundError


def test_analyze_file_off_skips_speaker_similarity(
    sine_wav: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def should_not_call(*_a, **_kw):
        raise AssertionError("speaker-similarity pipeline must not run")

    monkeypatch.setattr(
        native_inference,
        "compute_speaker_embedding",
        should_not_call,
    )

    result = native_inference.analyze_file(sine_wav, AnalysisConfig())

    assert result.speaker_similarity is None


def test_analyze_file_attaches_speaker_similarity_on_happy_path(
    sine_wav: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _wire_similarity_stubs(monkeypatch)
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = native_inference.analyze_file(sine_wav, config)

    assert result.speaker_similarity is not None
    assert result.speaker_similarity.reference_name == "my_target"
    # (0.6, 0.8, 0, ...) dotted with itself normalised = 1.0
    assert result.speaker_similarity.cosine_similarity == pytest.approx(1.0)
    assert result.speaker_similarity.embedding_model_name == ("wespeaker_voxceleb_resnet34")
    assert result.speaker_similarity.embedding_model_version == "LM"


def test_precomputed_embedding_is_reused_for_similarity(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _wire_similarity_stubs(monkeypatch)

    def should_not_infer(*_a, **_kw):
        raise AssertionError("precomputed embedding must avoid duplicate inference")

    monkeypatch.setattr(native_inference, "compute_speaker_embedding", should_not_infer)
    embedding = np.array([0.6, 0.8] + [0.0] * 254, dtype=np.float32)
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    similarity, reason = native_inference.try_compute_speaker_similarity(
        sine_200hz,
        44_100,
        config,
        speaker_embedding=(embedding, "wespeaker_voxceleb_resnet34", "LM"),
    )

    assert reason is None
    assert similarity is not None
    assert similarity.cosine_similarity == pytest.approx(1.0)


def test_try_compute_speaker_embedding_is_optional(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(native_inference.neural, "is_available", lambda: False)

    embedding, reason = native_inference.try_compute_speaker_embedding(sine_200hz, 44_100)

    assert embedding is None
    assert reason == "onnxruntime_not_available"


# ---------------------------------------------------------------------------
# End-to-end gate → evidence-reason coverage.
#
# The gate chain's value is that callers and the UI can trust the
# emitted reason code to match the actual failure. Each test below
# triggers exactly one gate and then pins the evidence reason on the
# final AnalysisResult, not just the nested helper output. A refactor
# that swapped two reason codes would get caught here even if the
# build_metric_evidence unit tests still passed.
# ---------------------------------------------------------------------------


def _reason_for(result) -> str:
    evidence = result.metric_evidence["speaker_similarity"]
    assert evidence.confidence == "unavailable"
    assert len(evidence.reasons) == 1
    return evidence.reasons[0]


def test_evidence_reason_no_reference(
    sine_wav: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _wire_similarity_stubs(monkeypatch)
    config = AnalysisConfig(speaker_similarity_method="cosine")

    result = native_inference.analyze_file(sine_wav, config)

    assert _reason_for(result) == "no_reference"


def test_evidence_reason_enrollment_not_found(
    sine_wav: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vocal_analyzer.storage.enrollments import EnrollmentNotFoundError

    _wire_similarity_stubs(
        monkeypatch,
        enrollment_raises=EnrollmentNotFoundError("ghost"),
    )
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = native_inference.analyze_file(sine_wav, config)

    assert _reason_for(result) == "enrollment_not_found"


def test_evidence_reason_enrollment_malformed(
    sine_wav: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _wire_similarity_stubs(
        monkeypatch,
        enrollment_raises=ValueError("bad JSON in enrollment"),
    )
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = native_inference.analyze_file(sine_wav, config)

    assert _reason_for(result) == "enrollment_malformed"


def test_evidence_reason_sample_rate_below_16khz(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # 8 kHz sine — below the neural gate's 16 kHz minimum. The analyzer
    # must skip at the sample-rate gate before it even tries to open
    # the ONNX session.
    sr = 8_000
    t = np.linspace(0, 3.0, sr * 3, endpoint=False)
    low_rate = parselmouth.Sound(0.5 * np.sin(2 * np.pi * 200 * t), sampling_frequency=sr)

    def should_not_call(*_a, **_kw):
        raise AssertionError("pipeline must not open the session at <16kHz")

    _wire_similarity_stubs(monkeypatch)
    monkeypatch.setattr(
        native_inference,
        "compute_speaker_embedding",
        should_not_call,
    )
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    path = tmp_path / "low_rate.wav"
    low_rate.save(str(path), "WAV")
    result = native_inference.analyze_file(path, config)

    assert _reason_for(result) == "sample_rate_below_16khz"


def test_evidence_reason_onnxruntime_not_available(
    sine_wav: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _wire_similarity_stubs(monkeypatch, runtime_available=False)
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = native_inference.analyze_file(sine_wav, config)

    assert _reason_for(result) == "onnxruntime_not_available"


def test_evidence_reason_model_not_downloaded(
    sine_wav: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _wire_similarity_stubs(monkeypatch, model_exists=False)
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = native_inference.analyze_file(sine_wav, config)

    assert _reason_for(result) == "model_not_downloaded"


@pytest.mark.parametrize(
    "enrollment",
    [
        pytest.param(_fake_enrollment(model_name="other", model_version="v1"), id="other-model"),
        pytest.param(
            _fake_enrollment(artifact_sha256=None, preprocessing_id=None), id="legacy"
        ),
        pytest.param(_fake_enrollment(artifact_sha256="c" * 64), id="other-artifact"),
        pytest.param(_fake_enrollment(preprocessing_id="d" * 64), id="other-preprocessing"),
    ],
)
def test_evidence_reason_embedding_model_mismatch(
    sine_wav: Path,
    monkeypatch: pytest.MonkeyPatch,
    enrollment,
) -> None:
    _wire_similarity_stubs(monkeypatch, enrollment=enrollment)
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = native_inference.analyze_file(sine_wav, config)

    assert _reason_for(result) == "embedding_model_mismatch"


def test_evidence_reason_model_integrity_mismatch(
    sine_wav: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vocal_analyzer.engine.neural.manifest import ModelIntegrityError

    _wire_similarity_stubs(
        monkeypatch,
        embedding_raises=ModelIntegrityError("sha mismatch"),
    )
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = native_inference.analyze_file(sine_wav, config)

    assert _reason_for(result) == "model_integrity_mismatch"


def test_evidence_reason_audio_too_short(
    sine_wav: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vocal_analyzer.engine.neural.speaker_embedding import AudioTooShortError

    _wire_similarity_stubs(
        monkeypatch,
        embedding_raises=AudioTooShortError("too short"),
    )
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = native_inference.analyze_file(sine_wav, config)

    assert _reason_for(result) == "audio_too_short"


def test_evidence_reason_embedding_unusable(
    sine_wav: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vocal_analyzer.engine.neural.speaker_embedding import EmbeddingUnusableError

    _wire_similarity_stubs(
        monkeypatch,
        embedding_raises=EmbeddingUnusableError("zero norm"),
    )
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = native_inference.analyze_file(sine_wav, config)

    assert _reason_for(result) == "embedding_unusable"


def test_evidence_reason_inference_failed(
    sine_wav: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vocal_analyzer.engine.neural.speaker_embedding import InferenceFailedError

    _wire_similarity_stubs(
        monkeypatch,
        embedding_raises=InferenceFailedError("provider crashed"),
    )
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = native_inference.analyze_file(sine_wav, config)

    assert _reason_for(result) == "inference_failed"


def test_evidence_reason_happy_path_is_descriptive_cue(
    sine_wav: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _wire_similarity_stubs(monkeypatch)
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = native_inference.analyze_file(sine_wav, config)

    evidence = result.metric_evidence["speaker_similarity"]
    assert evidence.confidence == "moderate"
    assert evidence.reasons == ("descriptive_cue",)


def test_evidence_reason_onnxruntime_disappears_mid_run(
    sine_wav: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # is_available() said yes, but compute_speaker_embedding later
    # raised OnnxRuntimeNotAvailableError (unlikely in practice, but
    # the analyzer has a dedicated branch for it at the session-open
    # site). That branch must still emit onnxruntime_not_available
    # and not let the raise escape.
    _wire_similarity_stubs(
        monkeypatch,
        embedding_raises=native_inference.neural.OnnxRuntimeNotAvailableError(
            "runtime vanished",
        ),
    )
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = native_inference.analyze_file(sine_wav, config)

    assert _reason_for(result) == "onnxruntime_not_available"


def test_evidence_reason_embedding_unusable_on_dim_mismatch(
    sine_wav: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Enrollment stores a 256-d vector (the pinned manifest's output
    # dimensionality), but a hand-tampered JSON or an upstream model
    # that silently changed its output dim could produce a different
    # size on the live recording. cosine_similarity then raises
    # ValueError ("shape mismatch"), and the analyzer must route that
    # through the gate chain instead of crashing the analysis.
    _wire_similarity_stubs(
        monkeypatch,
        # Live embedding has a different length than the enrollment's 256.
        embedding=np.array([0.6, 0.8, 0.0, 0.0], dtype=np.float32),
    )
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = native_inference.analyze_file(sine_wav, config)

    assert _reason_for(result) == "embedding_unusable"


def test_evidence_reason_enrollment_malformed_handles_non_dict_json(
    sine_wav: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A hand-edited enrollment file containing a JSON list or null
    # raises TypeError inside Enrollment.from_dict. The analyzer must
    # catch it as enrollment_malformed rather than propagating.
    _wire_similarity_stubs(
        monkeypatch,
        enrollment_raises=TypeError("'list' object is not subscriptable"),
    )
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = native_inference.analyze_file(sine_wav, config)

    assert _reason_for(result) == "enrollment_malformed"
