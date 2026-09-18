"""Tests for benchmarks.perf.measure — uses synthetic audio, no fixture needed."""

import importlib
import itertools
import sys
import tracemalloc
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import parselmouth
import pytest

import benchmarks.perf.measure as perf_measure
from benchmarks.perf.measure import (
    check_scaling_linearity,
    measure_analysis,
    measure_cli_subprocesses,
    measure_file_info,
    measure_imports,
    measure_memory,
    measure_scaling,
    measure_web_pipeline,
)

pytestmark = pytest.mark.xdist_group(name="perf_measure")


def _speech_like_sound(*, duration: float) -> parselmouth.Sound:
    """Build deterministic speech-like audio with voiced and silent segments."""

    sr = 44100
    t = np.arange(0, duration, 1 / sr)
    signal = np.zeros(len(t))

    # Alternate voiced (180 Hz + harmonics) and silent segments.
    pos = 0
    for _i in range(10):
        voiced_len = int(0.3 * sr)
        silent_len = int(0.2 * sr)
        end_v = min(pos + voiced_len, len(signal))
        seg_t = np.arange(0, (end_v - pos) / sr, 1 / sr)[: end_v - pos]
        signal[pos:end_v] = 0.5 * np.sin(2 * np.pi * 180 * seg_t) + 0.2 * np.sin(
            2 * np.pi * 360 * seg_t
        )
        pos = end_v
        pos = min(pos + silent_len, len(signal))

    signal += np.random.default_rng(42).normal(0, 0.01, len(signal))
    return parselmouth.Sound(signal.astype(np.float64), sampling_frequency=sr)


@pytest.fixture(scope="module")
def speech_like_sound() -> parselmouth.Sound:
    """A minimal 1.5-second signal for the ordinary real-analysis smoke."""
    return _speech_like_sound(duration=1.5)


@pytest.fixture(scope="module")
def sustained_speech_like_sound() -> parselmouth.Sound:
    """The original 5-second signal retained for explicit performance tests."""
    return _speech_like_sound(duration=5.0)


@pytest.fixture
def stub_analysis(monkeypatch) -> list[perf_measure.AnalysisConfig]:
    """Replace acoustic DSP with deterministic timing for plumbing contracts."""
    seen_configs: list[perf_measure.AnalysisConfig] = []
    clock = itertools.count(step=0.001)

    def fake_analyze_sound(_sound, config):
        seen_configs.append(config)
        return SimpleNamespace(formants=SimpleNamespace(per_vowel=None))

    monkeypatch.setattr(perf_measure, "analyze_sound", fake_analyze_sound)
    monkeypatch.setattr(perf_measure.time, "perf_counter", clock.__next__)
    return seen_configs


@pytest.fixture
def analysis_measurement(
    speech_like_sound: parselmouth.Sound,
    stub_analysis,
) -> dict[str, object]:
    """A deterministic measurement for result-shape and positivity contracts.

    Real acoustic coverage lives in ``memory_measurement`` in the ordinary
    gate and in the explicitly marked sustained-workload tests below.
    """
    return measure_analysis(speech_like_sound, runs=1)


@pytest.fixture(scope="module")
def memory_measurement(speech_like_sound: parselmouth.Sound) -> dict[str, float]:
    """One minimal real analysis shared by the ordinary memory smoke tests."""
    return measure_memory(speech_like_sound)


@pytest.fixture
def scaling_measurement(
    speech_like_sound: parselmouth.Sound,
    stub_analysis,
) -> list[dict[str, object]]:
    """A deterministic scaling result for shape and selection contracts."""
    return measure_scaling(speech_like_sound, [1, "full"])


class TestMeasureImports:
    def test_returns_expected_keys(self):
        result = measure_imports()
        assert "parselmouth_ms" in result
        assert "vocal_analyzer_ms" in result
        assert "total_ms" in result

    def test_timings_positive(self):
        result = measure_imports()
        assert result["parselmouth_ms"] >= 0
        assert result["vocal_analyzer_ms"] >= 0
        assert result["total_ms"] >= 0

    def test_restores_modules_after_failed_reimport(self, monkeypatch):
        original_parselmouth = sys.modules["parselmouth"]
        original_analyzer = sys.modules["vocal_analyzer.engine.analyzer"]
        real_import_module = importlib.import_module

        def fake_import_module(name):
            if name == "parselmouth":
                raise ImportError("boom")
            return real_import_module(name)

        monkeypatch.setattr(importlib, "import_module", fake_import_module)

        with pytest.raises(ImportError, match="boom"):
            measure_imports()

        assert sys.modules["parselmouth"] is original_parselmouth
        assert sys.modules["vocal_analyzer.engine.analyzer"] is original_analyzer


class TestMeasureAnalysis:
    def test_returns_expected_keys(self, analysis_measurement):
        result = analysis_measurement
        assert "duration_seconds" in result
        assert "modes" in result
        for mode in ("whole", "per_vowel", "both"):
            assert mode in result["modes"]
            m = result["modes"][mode]
            assert "median_ms" in m
            assert "min_ms" in m
            assert "max_ms" in m
            assert "runs" in m

    def test_timing_positive(self, analysis_measurement):
        result = analysis_measurement
        for mode in ("whole", "per_vowel", "both"):
            assert result["modes"][mode]["median_ms"] > 0

    def test_runs_count_matches(self, speech_like_sound, monkeypatch):
        """The run count threads through to every mode's reported timings.

        Uses a fake analyze_sound (the pattern from test_preserves_config_flags)
        so the run-count plumbing is exercised without ~7s of real DSP. Each
        mode does one discarded warmup call plus ``runs`` timed calls, and the
        reported ``runs`` reflects only the timed calls.
        """
        runs = 3
        calls_per_mode: dict[str, int] = {}

        def fake_analyze_sound(_sound, config):
            calls_per_mode[config.formant_mode] = calls_per_mode.get(config.formant_mode, 0) + 1
            return SimpleNamespace(formants=SimpleNamespace(per_vowel=None))

        monkeypatch.setattr(perf_measure, "analyze_sound", fake_analyze_sound)

        result = measure_analysis(speech_like_sound, runs=runs)

        for mode in ("whole", "per_vowel", "both"):
            assert result["modes"][mode]["runs"] == runs
            # One warmup call is discarded before the ``runs`` timed calls.
            assert calls_per_mode[mode] == runs + 1

    def test_rejects_runs_below_one(self, speech_like_sound):
        with pytest.raises(ValueError, match="runs must be >= 1"):
            measure_analysis(speech_like_sound, runs=0)

    def test_preserves_config_flags(self, speech_like_sound, monkeypatch):
        seen_configs = []

        def fake_analyze_sound(_sound, config):
            seen_configs.append(config)
            return SimpleNamespace(formants=SimpleNamespace(per_vowel=None))

        monkeypatch.setattr(perf_measure, "analyze_sound", fake_analyze_sound)

        config = perf_measure.AnalysisConfig(
            adaptive_pitch=False,
            optimize_formant_ceiling=False,
            max_formant=5100.0,
        )
        result = measure_analysis(speech_like_sound, config=config, runs=1)

        assert result["modes"]["whole"]["runs"] == 1
        assert {cfg.formant_mode for cfg in seen_configs} == {"whole", "per_vowel", "both"}
        assert all(cfg.adaptive_pitch is False for cfg in seen_configs)
        assert all(cfg.optimize_formant_ceiling is False for cfg in seen_configs)
        assert all(cfg.max_formant == 5100.0 for cfg in seen_configs)


class TestMeasureMemory:
    def test_returns_expected_keys(self, memory_measurement):
        result = memory_measurement
        assert "peak_rss_mb" in result
        assert "analysis_peak_mb" in result
        assert "audio_array_mb" in result

    def test_values_positive(self, memory_measurement):
        result = memory_measurement
        assert result["peak_rss_mb"] > 0
        assert result["analysis_peak_mb"] >= 0
        assert result["audio_array_mb"] > 0

    def test_stops_tracemalloc_when_analysis_fails(self, speech_like_sound, monkeypatch):
        assert tracemalloc.is_tracing() is False

        def boom(*_args, **_kwargs):
            raise RuntimeError("analysis failed")

        monkeypatch.setattr(perf_measure, "analyze_sound", boom)

        with pytest.raises(RuntimeError, match="analysis failed"):
            measure_memory(speech_like_sound)

        assert tracemalloc.is_tracing() is False


class TestMeasureScaling:
    def test_skips_durations_exceeding_fixture(self, speech_like_sound, stub_analysis):
        # Fixture is 1.5 seconds; 10s should be skipped.
        rows = measure_scaling(speech_like_sound, [1, 10])
        durations = [r["duration_s"] for r in rows]
        assert 1 in durations
        assert 10 not in durations

    def test_full_duration_included(self, scaling_measurement):
        rows = scaling_measurement
        durations = [r["duration_s"] for r in rows]
        assert len(durations) == 2
        assert durations[-1] == 1.5

    def test_returns_expected_keys(self, scaling_measurement):
        rows = scaling_measurement
        assert len(rows) == 2
        for row in rows:
            for key in ("duration_s", "both_ms", "whole_ms", "segments", "ms_per_s"):
                assert key in row

    @pytest.mark.parametrize("durations", [[2.5], ["2.5"], [0], [-1], [True], [object()]])
    def test_rejects_invalid_duration_types(self, speech_like_sound, durations):
        with pytest.raises(ValueError, match="Invalid scaling duration"):
            measure_scaling(speech_like_sound, durations)

    def test_preserves_config_flags(self, speech_like_sound, monkeypatch):
        seen_configs = []

        def fake_analyze_sound(_sound, config):
            seen_configs.append(config)
            return SimpleNamespace(formants=SimpleNamespace(per_vowel=None))

        monkeypatch.setattr(perf_measure, "analyze_sound", fake_analyze_sound)

        config = perf_measure.AnalysisConfig(
            adaptive_pitch=False,
            optimize_formant_ceiling=False,
            max_formant=5100.0,
        )
        rows = measure_scaling(speech_like_sound, [1], config=config)

        assert len(rows) == 1
        assert {cfg.formant_mode for cfg in seen_configs} == {"both", "whole"}
        assert all(cfg.adaptive_pitch is False for cfg in seen_configs)
        assert all(cfg.optimize_formant_ceiling is False for cfg in seen_configs)
        assert all(cfg.max_formant == 5100.0 for cfg in seen_configs)


class TestCheckScalingLinearity:
    def test_linear_rates(self):
        rows = [
            {"ms_per_s": 30.0},
            {"ms_per_s": 32.0},
            {"ms_per_s": 29.0},
        ]
        assert check_scaling_linearity(rows) is True

    def test_nonlinear_rates(self):
        rows = [
            {"ms_per_s": 30.0},
            {"ms_per_s": 60.0},
        ]
        assert check_scaling_linearity(rows) is False

    def test_single_row_is_linear(self):
        assert check_scaling_linearity([{"ms_per_s": 30.0}]) is True

    def test_empty_is_linear(self):
        assert check_scaling_linearity([]) is True


class TestMeasureFileInfo:
    def test_returns_expected_keys(self, speech_like_sound):
        info = measure_file_info(speech_like_sound)
        assert info["duration_s"] == 1.5
        assert info["sample_rate"] == 44100
        assert info["channels"] == 1
        assert info["samples"] > 0
        assert info["array_mb"] > 0


class TestSustainedPerformanceWorkload:
    @pytest.mark.performance
    def test_real_analysis_modes(self, sustained_speech_like_sound):
        """Retain the original three-mode timing workload outside ordinary gates."""
        result = measure_analysis(sustained_speech_like_sound, runs=1)

        assert result["duration_seconds"] == 5.0
        assert set(result["modes"]) == {"whole", "per_vowel", "both"}
        assert all(mode["median_ms"] > 0 for mode in result["modes"].values())

    @pytest.mark.performance
    def test_real_scaling_slices(self, sustained_speech_like_sound):
        """Retain real full/sliced scaling and segment measurement coverage."""
        rows = measure_scaling(sustained_speech_like_sound, [2, "full"])

        assert [row["duration_s"] for row in rows] == [2, 5.0]
        assert all(row["both_ms"] > 0 for row in rows)
        assert all(row["whole_ms"] > 0 for row in rows)


class TestTranscriptionPerfPlumbing:
    def test_web_pipeline_threads_backend_and_reports_transcription_status(
        self,
        monkeypatch,
    ):
        captured: dict[str, object] = {}

        sound = SimpleNamespace(get_total_duration=lambda: 10.0)
        transcript = SimpleNamespace(
            full_text="hello world",
            segments=[SimpleNamespace(text="hello", start=0.0, end=0.5)],
            backend_name="mlx",
        )
        result = SimpleNamespace(
            formants=SimpleNamespace(formant_ceiling_hz=5500.0),
            pitch=SimpleNamespace(median=180.0),
            voiced_times=np.array([0.1, 0.2]),
        )
        workspace = SimpleNamespace(sound=sound, formant_analysis=None)

        def fake_transcribe(path, *, model_name, backend):
            captured["model_name"] = model_name
            captured["backend"] = backend
            return transcript

        monkeypatch.setattr(perf_measure, "load_audio", lambda _path: sound)
        monkeypatch.setattr(
            "vocal_analyzer.engine.transcription.transcribe_audio",
            fake_transcribe,
        )
        monkeypatch.setattr(
            perf_measure,
            "_analyze_via_workspace",
            lambda *_args, **_kwargs: (workspace, result),
        )
        monkeypatch.setattr(
            perf_measure,
            "extract_timeline_from_workspace",
            lambda _workspace: SimpleNamespace(),
        )
        monkeypatch.setattr(perf_measure, "extract_segment_formants", lambda *a, **k: [])
        monkeypatch.setattr(perf_measure, "_prepare_web_display_payload", lambda *a: {})

        measured = measure_web_pipeline(
            Path("voice.wav"),
            runs=1,
            include_transcription=True,
            whisper_model="small",
            whisper_backend="mlx",
        )

        assert captured == {"model_name": "small", "backend": "mlx"}
        assert measured["transcription"]["requested_backend"] == "mlx"
        assert measured["transcription"]["backend"] == "mlx"
        assert measured["transcription"]["word_count"] == 1
        assert measured["transcription"]["rtf"] >= 0

    def test_cli_subprocesses_pass_backend_flag(self, monkeypatch):
        commands: list[list[str]] = []

        def fake_measure(command, *, runs):
            commands.append(command)
            return {"status": "ok", "runs": runs, "command": command}

        monkeypatch.setattr(perf_measure, "_transcription_deps_available", lambda _b: True)
        monkeypatch.setattr(perf_measure, "_measure_subprocess_command", fake_measure)

        measure_cli_subprocesses(
            Path("voice.wav"),
            runs=1,
            include_transcription=True,
            whisper_model="small",
            whisper_backend="mlx",
        )

        transcribe_command = commands[1]
        assert "--backend" in transcribe_command
        assert transcribe_command[transcribe_command.index("--backend") + 1] == "mlx"
