"""Tests for optional external comparators."""

from __future__ import annotations

import sys
from importlib import import_module
from math import log10
from pathlib import Path
from types import ModuleType

import pytest

from benchmarks.validation import comparators, export_opensmile
from tests.helpers.optional_dependencies import dependency_required, skip_or_fail

_REQUIRE_COMPARATORS = "VOCAL_REQUIRE_COMPARATORS"

# Importing librosa compiles functions into one cache folder that every worker shares, and
# numba writes it without a lock. One worker does all of it.
pytestmark = pytest.mark.xdist_group(name="librosa")


def _import_dependency(name: str) -> ModuleType:
    if dependency_required(_REQUIRE_COMPARATORS):
        return import_module(name)
    return pytest.importorskip(name)


def test_pyin_pitch_reports_skipped_when_librosa_missing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setitem(sys.modules, "librosa", None)

    result = comparators.pyin_pitch(tmp_path / "nonexistent.wav")

    assert result["comparator"] == "pyin"
    assert result["status"] == "skipped"
    assert result["reason"] == "dep_missing"
    assert result["values"] == {}


def test_pyin_pitch_reports_error_when_audio_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    _import_dependency("librosa")

    result = comparators.pyin_pitch(Path("/tmp/definitely-not-a-real-audio-file.wav"))

    assert result["status"] == "error"
    assert result["reason"] is not None
    assert "audio_missing" in result["reason"]


@pytest.mark.parametrize(
    "exc_class",
    [
        pytest.param(ValueError, id="ValueError"),
        pytest.param(FileNotFoundError, id="FileNotFoundError"),
        pytest.param(IsADirectoryError, id="IsADirectoryError"),
    ],
)
def test_pyin_pitch_load_failure_stamps_exception_type(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    exc_class: type[BaseException],
) -> None:
    """Each narrowed librosa.load exception type must stamp its class name
    into the reason field."""
    librosa = _import_dependency("librosa")

    audio_path = tmp_path / "fake.wav"
    audio_path.write_bytes(b"")

    def _raise(*_args: object, **_kwargs: object) -> tuple[object, int]:
        raise exc_class("synthetic decode failure")

    monkeypatch.setattr(librosa, "load", _raise)

    result = comparators.pyin_pitch(audio_path)

    assert result["status"] == "error"
    assert result["reason"] is not None
    assert result["reason"].startswith(f"load_failed: {exc_class.__name__}:")


def test_pyin_pitch_load_failure_catches_libsndfile_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    librosa = _import_dependency("librosa")
    soundfile = _import_dependency("soundfile")
    libsnd_error = getattr(soundfile, "LibsndfileError", None)
    if not isinstance(libsnd_error, type):
        skip_or_fail("soundfile has no LibsndfileError", flag=_REQUIRE_COMPARATORS)

    audio_path = tmp_path / "fake.wav"
    audio_path.write_bytes(b"")

    def _raise(*_args: object, **_kwargs: object) -> tuple[object, int]:
        raise libsnd_error(1, prefix="synthetic libsndfile failure: ")

    monkeypatch.setattr(librosa, "load", _raise)

    result = comparators.pyin_pitch(audio_path)

    assert result["status"] == "error"
    assert result["reason"] is not None
    assert result["reason"].startswith("load_failed: LibsndfileError:")


@pytest.mark.parametrize(
    "exc_class",
    [
        pytest.param(ValueError, id="ValueError"),
    ],
)
def test_pyin_pitch_pyin_failure_stamps_exception_type(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    exc_class: type[BaseException],
) -> None:
    """Each narrowed librosa.pyin exception type must stamp its class name
    into the reason field — the pyin failure path is distinct from load."""
    librosa = _import_dependency("librosa")
    numpy = _import_dependency("numpy")

    audio_path = tmp_path / "fake.wav"
    audio_path.write_bytes(b"")

    def _fake_load(*_args: object, **_kwargs: object) -> tuple[object, int]:
        return numpy.zeros(2048, dtype="float32"), 22_050

    def _raise(*_args: object, **_kwargs: object) -> tuple[object, object, object]:
        raise exc_class("synthetic pyin failure")

    monkeypatch.setattr(librosa, "load", _fake_load)
    monkeypatch.setattr(librosa, "pyin", _raise)

    result = comparators.pyin_pitch(audio_path)

    assert result["status"] == "error"
    assert result["reason"] is not None
    assert result["reason"].startswith(f"pyin_failed: {exc_class.__name__}:")


def test_pyin_pitch_pyin_failure_catches_parameter_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    librosa = _import_dependency("librosa")
    numpy = _import_dependency("numpy")
    exceptions = _import_dependency("librosa.util.exceptions")
    parameter_error = exceptions.ParameterError

    audio_path = tmp_path / "fake.wav"
    audio_path.write_bytes(b"")

    def _fake_load(*_args: object, **_kwargs: object) -> tuple[object, int]:
        return numpy.zeros(2048, dtype="float32"), 22_050

    def _raise(*_args: object, **_kwargs: object) -> tuple[object, object, object]:
        raise parameter_error("synthetic parameter failure")

    monkeypatch.setattr(librosa, "load", _fake_load)
    monkeypatch.setattr(librosa, "pyin", _raise)

    result = comparators.pyin_pitch(audio_path)

    assert result["status"] == "error"
    assert result["reason"] is not None
    assert result["reason"].startswith("pyin_failed: ParameterError:")


def test_pyin_pitch_reports_error_for_empty_audio(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A zero-sample librosa.load result must surface as status=error,
    not bubble through to pyin and explode there."""
    librosa = _import_dependency("librosa")
    numpy = _import_dependency("numpy")

    audio_path = tmp_path / "empty.wav"
    audio_path.write_bytes(b"")

    monkeypatch.setattr(
        librosa,
        "load",
        lambda *_a, **_kw: (numpy.zeros(0, dtype="float32"), 22_050),
    )

    result = comparators.pyin_pitch(audio_path)

    assert result["status"] == "error"
    assert result["reason"] == "empty_audio"


def test_pyin_pitch_reports_ok_with_nan_median_for_all_unvoiced(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """An all-unvoiced clip (pyin returns all-NaN f0) must return ok with
    NaN median and 0.0 percentage_voiced — not an error. A future
    isfinite-pre-check that flipped this to error would silently turn
    legitimate unvoiced gold-standard rows into spurious findings."""
    librosa = _import_dependency("librosa")
    numpy = _import_dependency("numpy")
    from math import isnan

    audio_path = tmp_path / "unvoiced.wav"
    audio_path.write_bytes(b"")

    samples = numpy.zeros(4096, dtype="float32")
    monkeypatch.setattr(librosa, "load", lambda *_a, **_kw: (samples, 22_050))

    nan_array = numpy.full(64, numpy.nan)
    monkeypatch.setattr(
        librosa,
        "pyin",
        lambda *_a, **_kw: (nan_array, nan_array, nan_array),
    )

    result = comparators.pyin_pitch(audio_path)

    assert result["status"] == "ok"
    assert isnan(result["values"]["median_hz"])
    assert result["values"]["percentage_voiced"] == 0.0


def test_pyin_pitch_returns_median_when_librosa_available(tmp_path: Path) -> None:
    librosa = _import_dependency("librosa")
    numpy = _import_dependency("numpy")
    soundfile = _import_dependency("soundfile")

    sample_rate = 22_050
    duration_seconds = 1.0
    frequency_hz = 220.0
    samples = numpy.sin(
        2
        * numpy.pi
        * frequency_hz
        * numpy.linspace(0.0, duration_seconds, int(sample_rate * duration_seconds), endpoint=False)
    ).astype("float32")
    audio_path = tmp_path / "sine.wav"
    soundfile.write(audio_path, samples, sample_rate)

    # Sanity-check the fixture encodes a tone librosa can read.
    loaded, loaded_sr = librosa.load(str(audio_path), sr=None, mono=True)
    assert loaded.size > 0
    assert loaded_sr == sample_rate

    result = comparators.pyin_pitch(audio_path)

    assert result["status"] == "ok"
    assert "median_hz" in result["values"]
    assert abs(result["values"]["median_hz"] - frequency_hz) < 10.0


def test_voice_quality_offline_reference_loads_frozen_values() -> None:
    result = comparators.voice_quality_offline_reference("synthetic-vq-breathy-a")

    assert result["comparator"] == "voice_quality_offline"
    assert result["status"] == "ok"
    assert result["values"]["voice_quality.cpps_db"] == pytest.approx(18.44)
    assert result["values"]["voice_quality.jitter_local_percent"] == pytest.approx(0.0116202144)
    assert result["values"]["voice_quality.shimmer_local_percent"] == pytest.approx(1.04955885)


def test_opensmile_rows_from_features_converts_units() -> None:
    rows = export_opensmile.rows_from_features(
        "entry",
        {
            "jitterLocal_sma3nz_amean": 0.0025,
            "shimmerLocaldB_sma3nz_amean": 20.0 * log10(1.03),
        },
        tool_version="opensmile-python test",
    )

    by_metric = {row["metric_path"]: row for row in rows}
    assert by_metric["voice_quality.jitter_local_percent"]["value"] == "0.25"
    assert float(by_metric["voice_quality.shimmer_local_percent"]["value"]) == pytest.approx(3.0)
    assert by_metric["voice_quality.shimmer_local_percent"]["source_column"] == (
        "shimmerLocaldB_sma3nz_amean"
    )


def test_export_opensmile_processes_wav_when_available(tmp_path: Path) -> None:
    _import_dependency("opensmile")
    np = _import_dependency("numpy")
    parselmouth = _import_dependency("parselmouth")

    sample_rate = 16_000
    duration_seconds = 1.0
    t = np.linspace(0.0, duration_seconds, int(sample_rate * duration_seconds), endpoint=False)
    samples = 0.2 * np.sin(2.0 * np.pi * 220.0 * t)
    audio_path = tmp_path / "sine.wav"
    parselmouth.Sound(samples, sampling_frequency=sample_rate).save(
        str(audio_path),
        parselmouth.SoundFileFormat.WAV,
    )

    rows = export_opensmile.export_audio_file("sine", audio_path)

    assert {row["metric_path"] for row in rows} == {
        "voice_quality.jitter_local_percent",
        "voice_quality.shimmer_local_percent",
    }
    assert all(row["comparator"] == "voice_quality_offline" for row in rows)
    assert all(row["tool"] == "openSMILE" for row in rows)


def test_voice_quality_offline_reference_skips_missing_file(tmp_path: Path) -> None:
    result = comparators.voice_quality_offline_reference(
        "synthetic-vq-clean-a",
        tmp_path / "missing.csv",
    )

    assert result["status"] == "skipped"
    assert result["reason"] == "reference_file_missing"


@pytest.mark.parametrize(
    ("csv_text", "entry_id", "reason"),
    [
        pytest.param(
            "entry_id,comparator,metric_path,value\n"
            "other,voice_quality_offline,voice_quality.cpps_db,10.0\n",
            "missing",
            "entry_missing: missing",
            id="entry_missing",
        ),
        pytest.param(
            "entry_id,comparator,metric_path,value\n"
            "entry,voice_quality_offline,voice_quality.cpps_db,not-a-number\n",
            "entry",
            "non_numeric_value: voice_quality.cpps_db",
            id="non_numeric_value",
        ),
        pytest.param(
            "entry_id,comparator,metric_path,value\n"
            "entry,voice_quality_offline,voice_quality.cpps_db\n",
            "entry",
            "missing_value: voice_quality.cpps_db",
            id="short_row_missing_value",
        ),
        pytest.param(
            "entry_id,comparator,value\nentry,voice_quality_offline,10.0\n",
            "entry",
            "missing_columns: metric_path",
            id="missing_columns",
        ),
    ],
)
def test_voice_quality_offline_reference_reports_csv_error(
    tmp_path: Path,
    csv_text: str,
    entry_id: str,
    reason: str,
) -> None:
    reference_csv = tmp_path / "refs.csv"
    reference_csv.write_text(csv_text)

    result = comparators.voice_quality_offline_reference(entry_id, reference_csv)

    assert result["status"] == "error"
    assert result["reason"] == reason


def test_voice_quality_offline_reference_reports_all_row_errors(tmp_path: Path) -> None:
    reference_csv = tmp_path / "refs.csv"
    reference_csv.write_text(
        "entry_id,comparator,metric_path,value\n"
        "entry,bogus,voice_quality.cpps_db,10.0\n"
        "entry,voice_quality_offline,,10.0\n"
        "entry,voice_quality_offline,voice_quality.jitter_local_percent,nan\n"
    )

    result = comparators.voice_quality_offline_reference("entry", reference_csv)

    assert result["status"] == "error"
    assert result["reason"] is not None
    assert "unsupported_comparator: bogus" in result["reason"]
    assert "missing_metric_path" in result["reason"]
    assert "non_finite_value: voice_quality.jitter_local_percent" in result["reason"]


def test_voice_quality_offline_reference_reports_read_failure(tmp_path: Path) -> None:
    result = comparators.voice_quality_offline_reference("entry", tmp_path)

    assert result["status"] == "error"
    assert result["reason"] is not None
    assert result["reason"].startswith("read_failed: ")
