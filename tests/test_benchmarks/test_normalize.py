from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import parselmouth
import pytest

from benchmarks import normalize
from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest


def _manifest() -> SuiteManifest:
    return SuiteManifest(
        name="test-suite",
        version="v1",
        archives={
            "test-archive": ArchiveSpec(key="test-archive", url="http://example.com", format="zip")
        },
        entries=(
            CorpusEntry(
                entry_id="test-entry",
                dataset="test-ds",
                archive_key="test-archive",
                source_name="test.wav",
                speaker_id="spk",
                language="en",
                bucket="test",
                expected_stressor="none",
            ),
        ),
    )


def _synthetic_manifest() -> SuiteManifest:
    return SuiteManifest(
        name="gold-standard",
        version="v0.5",
        archives={
            "synthetic": ArchiveSpec(
                key="synthetic",
                url="generated://vocal-analyzer/synthetic-formants-v1",
                format="synthetic_formants",
            )
        },
        entries=(
            CorpusEntry(
                entry_id="synthetic-vq-clean-a",
                dataset="synthetic_voice_quality",
                archive_key="synthetic",
                source_name="synthetic-vq-clean-a.wav",
                speaker_id="synthetic-vq",
                language="und",
                bucket="synthetic_voice_quality_anchor",
                expected_stressor="seeded-noise smoke check",
            ),
        ),
    )


def test_normalize_entry_matches_production_preprocessing_below_16_bit_resolution(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(normalize, "NORMALIZED_DIR", tmp_path / "normalized")
    monkeypatch.setattr(normalize, "ensure_layout", lambda: None)
    rate = 48_000
    time = np.arange(rate) / rate
    # A tone that fades to a level below one 16-bit step (3.1e-5) over its second half.
    samples = 0.5 * np.sin(2 * np.pi * 220.0 * time) * np.where(time < 0.5, 1.0, 1e-5)
    raw = tmp_path / "raw.wav"
    parselmouth.Sound(samples, sampling_frequency=rate).save(
        str(raw), parselmouth.SoundFileFormat.WAV_32
    )
    manifest = _manifest()

    normalized = parselmouth.Sound(
        str(normalize.normalize_entry(manifest, manifest.entries[0], raw))
    )

    in_memory = parselmouth.Sound(str(raw)).resample(16_000, 50)
    assert normalized.sampling_frequency == 16_000
    assert np.max(np.abs(normalized.values - in_memory.values)) < 1e-8
    assert np.count_nonzero(normalized.values[0, 8_000:] == 0.0) == 0


class _FakeSound:
    """Tracks normalization operations for test assertions."""

    def __init__(
        self,
        *,
        n_channels: int = 1,
        sampling_frequency: int = 44_100,
        peak: float = 0.5,
    ) -> None:
        self.n_channels = n_channels
        self.sampling_frequency = sampling_frequency
        self.values = np.array([[peak, -peak * 0.5, peak * 0.3]])
        self.calls: list[str] = []

    def convert_to_mono(self) -> _FakeSound:
        self.calls.append("convert_to_mono")
        mono = _FakeSound(
            n_channels=1,
            sampling_frequency=self.sampling_frequency,
            peak=float(abs(self.values).max()),
        )
        mono.calls = self.calls
        return mono

    def resample(self, sample_rate: int, precision: int) -> _FakeSound:
        self.calls.append(f"resample:{sample_rate}:{precision}")
        result = _FakeSound(
            n_channels=1,
            sampling_frequency=sample_rate,
            peak=float(abs(self.values).max()),
        )
        result.calls = self.calls
        return result

    def scale_peak(self, target: float) -> None:
        self.calls.append(f"scale_peak:{target}")

    def save(self, path: str, _format: object) -> None:
        self.calls.append("save")
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(b"fake-wav")


def _setup(monkeypatch, tmp_path: Path, **sound_kwargs) -> _FakeSound:
    """Wire up monkeypatches and return the fake sound."""
    fake = _FakeSound(**sound_kwargs)
    _sf = type("SF", (), {"WAV": "wav", "WAV_32": "wav32"})
    _pm = type("PM", (), {"Sound": staticmethod(lambda _p: fake), "SoundFileFormat": _sf()})()
    monkeypatch.setattr(normalize, "parselmouth", _pm)
    monkeypatch.setattr(normalize, "NORMALIZED_DIR", tmp_path / "normalized")
    monkeypatch.setattr(normalize, "ensure_layout", lambda: None)
    return fake


def test_normalize_entry_converts_stereo_to_mono(monkeypatch, tmp_path: Path) -> None:
    fake = _setup(monkeypatch, tmp_path, n_channels=2)
    manifest = _manifest()
    normalize.normalize_entry(manifest, manifest.entries[0], tmp_path / "raw.wav")
    assert "convert_to_mono" in fake.calls


def test_normalize_entry_downsamples_to_the_production_rate(monkeypatch, tmp_path: Path) -> None:
    fake = _setup(monkeypatch, tmp_path, sampling_frequency=22_050)
    manifest = _manifest()
    normalize.normalize_entry(manifest, manifest.entries[0], tmp_path / "raw.wav")
    assert "resample:16000:50" in fake.calls


@pytest.mark.parametrize("sampling_frequency", [16_000, 8_000])
def test_normalize_entry_keeps_audio_at_or_below_16khz_at_its_rate(
    monkeypatch, tmp_path: Path, sampling_frequency: int
) -> None:
    fake = _setup(monkeypatch, tmp_path, sampling_frequency=sampling_frequency)
    manifest = _manifest()
    normalize.normalize_entry(manifest, manifest.entries[0], tmp_path / "raw.wav")
    assert not any(c.startswith("resample") for c in fake.calls)
    assert "save" in fake.calls


def test_normalize_entry_scales_peak_above_threshold(monkeypatch, tmp_path: Path) -> None:
    fake = _setup(monkeypatch, tmp_path, peak=1.0)
    manifest = _manifest()
    normalize.normalize_entry(manifest, manifest.entries[0], tmp_path / "raw.wav")
    assert "scale_peak:0.99" in fake.calls


def test_normalize_entry_skips_scaling_below_threshold(monkeypatch, tmp_path: Path) -> None:
    fake = _setup(monkeypatch, tmp_path, peak=0.5)
    manifest = _manifest()
    normalize.normalize_entry(manifest, manifest.entries[0], tmp_path / "raw.wav")
    assert not any(c.startswith("scale_peak") for c in fake.calls)


def test_normalize_entry_skips_existing_unless_force(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(normalize, "NORMALIZED_DIR", tmp_path / "normalized")
    monkeypatch.setattr(normalize, "ensure_layout", lambda: None)
    manifest = _manifest()

    destination = normalize.normalized_path(manifest, manifest.entries[0])
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(b"existing")

    sound_created = []
    original_fake = _FakeSound()

    def tracking_sound(_path: str) -> _FakeSound:
        sound_created.append(True)
        return original_fake

    _sf = type("SF", (), {"WAV": "wav", "WAV_32": "wav32"})
    pm = type("PM", (), {"Sound": staticmethod(tracking_sound), "SoundFileFormat": _sf()})()
    monkeypatch.setattr(normalize, "parselmouth", pm)

    # Without force: should skip
    normalize.normalize_entry(manifest, manifest.entries[0], tmp_path / "raw.wav")
    assert not sound_created

    # With force: should reprocess
    normalize.normalize_entry(manifest, manifest.entries[0], tmp_path / "raw.wav", force=True)
    assert sound_created


@pytest.mark.parametrize("stale", ["legacy", "raw", "normalized"])
def test_munson_normalization_rebuilds_stale_cache(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, stale: str
) -> None:
    fake = _setup(monkeypatch, tmp_path)
    manifest = _manifest()
    entry = replace(manifest.entries[0], dataset="munson_dolquist")
    raw = tmp_path / "raw.wav"
    raw.write_bytes(b"initial raw")
    destination = normalize.normalized_path(manifest, entry)
    if stale == "legacy":
        destination.parent.mkdir(parents=True)
        destination.write_bytes(b"legacy wav")
    else:
        normalize.normalize_entry(manifest, entry, raw)
        if stale == "raw":
            raw.write_bytes(b"repaired raw")
        else:
            destination.write_bytes(b"substitute wav")
    fake.calls.clear()

    assert normalize.normalize_entry(manifest, entry, raw) == destination
    assert fake.calls.count("save") == 1
    assert destination.read_bytes() == b"fake-wav"
    normalize.normalize_entry(manifest, entry, raw)
    assert fake.calls.count("save") == 1


def test_normalize_entry_copies_synthetic_provenance_sidecar(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _setup(monkeypatch, tmp_path)
    manifest = _synthetic_manifest()
    entry = manifest.entries[0]
    raw_path = tmp_path / "raw.wav"
    raw_path.write_bytes(b"raw")
    normalize.synthetic_formants.provenance_path(raw_path).write_text(
        '{"source_type":"synthetic_formants"}\n'
    )

    normalized = normalize.normalize_entry(manifest, entry, raw_path)

    assert normalize.synthetic_formants.provenance_path(normalized).read_text() == (
        '{"source_type":"synthetic_formants"}\n'
    )


def test_normalize_main_exits_cleanly_for_value_error(monkeypatch) -> None:
    monkeypatch.setattr(
        normalize,
        "_parse_args",
        lambda: SimpleNamespace(suite="sustained-vowel", subset="smoke", force=False),
    )
    monkeypatch.setattr(
        normalize,
        "manifest_for_subset",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError("bad subset")),
    )

    with pytest.raises(SystemExit, match="bad subset"):
        normalize.main()


def test_normalize_main_exits_cleanly_for_runtime_error(monkeypatch) -> None:
    monkeypatch.setattr(
        normalize,
        "_parse_args",
        lambda: SimpleNamespace(suite="public-seed", subset="all", force=False),
    )
    monkeypatch.setattr(
        normalize,
        "manifest_for_subset",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("network failure")),
    )

    with pytest.raises(SystemExit, match="network failure"):
        normalize.main()
