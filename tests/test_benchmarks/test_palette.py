from __future__ import annotations

import json
from pathlib import Path
from zipfile import ZipFile

import parselmouth
import pytest

from benchmarks import manifest_palette, normalize
from benchmarks.manifest_palette import ARCHIVE, build_manifest
from benchmarks.models import suite_lane
from benchmarks.suites import baseline_root
from benchmarks.validation import palette_vowels
from benchmarks.validation.palette_vowels import match_nucleus, read_vowels
from tests.helpers.streaming_audio import vowel_like_harmonic
from vocal_analyzer.models.results import VowelSegment
from vocal_analyzer.models.timeline import AlignedVowelSegment


def test_manifest_pairs_only_the_sentence_recordings() -> None:
    manifest = build_manifest(
        [
            "POV_123/POV_123_sent01.TextGrid",
            "POV_123/POV_123_cape01.wav",
            "POV_123/POV_123_sent01.wav",
            "__MACOSX/POV_123/POV_123_sent01.wav",
        ]
    )

    (entry,) = manifest.entries
    assert entry.entry_id == "palette-pov-123-sent01"
    assert entry.source_name == "POV_123_sent01.wav"
    assert entry.reference_source == {
        "kind": "phone_intervals",
        "textgrid_member": "POV_123/POV_123_sent01.TextGrid",
    }
    assert entry.expected_values is None
    assert not manifest.metric_tolerances
    assert suite_lane("palette", manifest) == "private-local"
    assert baseline_root("palette").parts[-3:] == ("private_local", "palette", "baselines")
    assert not ARCHIVE.commercial_use


def test_manifest_requires_one_grid_per_wav() -> None:
    wav = "POV_123/POV_123_sent01.wav"
    with pytest.raises(ValueError, match="Unpaired Palette"):
        build_manifest([wav, "POV_124/POV_124_sent02.TextGrid"])
    with pytest.raises(ValueError, match="Duplicate Palette"):
        build_manifest([wav, wav])


def test_phone_tier_preserves_vowel_timing_and_stress(tmp_path: Path) -> None:
    grid = tmp_path / "fixture.TextGrid"
    grid.write_text(
        """File type = "ooTextFile"
Object class = "TextGrid"

item []:
    item [1]:
        class = "IntervalTier"
        name = "words"
        intervals [1]:
            xmin = 0
            xmax = 0.5
            text = "AH0"
    item [2]:
        class = "IntervalTier"
        name = "phones"
        intervals [1]:
            xmin = 0
            xmax = 0.1
            text = "S"
        intervals [2]:
            xmin = 0.1
            xmax = 0.3
            text = "AE2"
        intervals [3]:
            xmin = 0.3
            xmax = 0.5
            text = ""
""",
        encoding="utf-8",
    )

    assert read_vowels(grid) == [AlignedVowelSegment("AE2", 0.1, 0.3, vowel_class="open", stress=2)]


def test_match_uses_nucleus_center_and_prefers_greater_overlap() -> None:
    vowel = AlignedVowelSegment("AA1", 1.0, 1.25)
    partly_overlapping = VowelSegment(0.75, 1.2, 0.45, 500, 1500, None, 1.0, "open")
    shorter = VowelSegment(1.05, 1.1, 0.05, 500, 1500, None, 1.0, "open")
    longer = VowelSegment(1.1, 1.25, 0.15, 500, 1500, None, 1.0, "open")

    assert match_nucleus(vowel, [partly_overlapping, shorter, longer]) is longer
    assert match_nucleus(AlignedVowelSegment("AH0", 1.25, 1.5), [longer]) is None


def test_report_reanalyzes_pinned_audio_instead_of_using_saved_formants(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    stem = "POV_123/POV_123_sent01"
    manifest = build_manifest([f"{stem}.wav", f"{stem}.TextGrid"])
    (entry,) = manifest.entries
    fixture = vowel_like_harmonic(sample_rate_hz=44_100)
    source = tmp_path / "source.wav"
    sound = parselmouth.Sound(fixture.samples, fixture.sample_rate_hz)
    sound.save(str(source), parselmouth.SoundFileFormat.WAV)
    archive_path = tmp_path / "palette.zip"
    with ZipFile(archive_path, "w") as archive:
        archive.write(source, f"{stem}.wav")
        archive.writestr(f"{stem}.TextGrid", "phone fixture")
    monkeypatch.setattr(palette_vowels, "ensure_archive", lambda: archive_path)
    monkeypatch.setattr(palette_vowels, "CORPUS_DIR", tmp_path)
    monkeypatch.setattr(normalize, "NORMALIZED_DIR", tmp_path / "normalized")
    monkeypatch.setattr(
        palette_vowels, "read_vowels", lambda grid: [AlignedVowelSegment("AA1", 0.0, 1.0)]
    )
    stale = normalize.normalized_path(manifest, entry)
    stale.parent.mkdir(parents=True)
    silence = parselmouth.Sound(fixture.samples * 0.0, fixture.sample_rate_hz)
    silence.save(str(stale), parselmouth.SoundFileFormat.WAV)
    (tmp_path / "metadata.json").write_text('{"suite": "palette", "corridor": "off"}')
    (tmp_path / "results.json").write_text(
        json.dumps([{"entry_id": entry.entry_id, "result": {"formants": {}}}])
    )

    report = palette_vowels.report_for_run(tmp_path)

    assert "| AA | 1 | 1 | 1 | 1 |" in report


def test_manifest_calls_the_shared_archive_resolver(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / f"{ARCHIVE.key}.zip"
    with ZipFile(path, "w") as archive:
        archive.writestr("POV_123/POV_123_sent01.wav", b"audio")
        archive.writestr("POV_123/POV_123_sent01.TextGrid", b"grid")
    monkeypatch.setattr(manifest_palette, "_SPEAKERS", 1)
    monkeypatch.setattr(manifest_palette, "_SENTENCES_PER_SPEAKER", 1)
    calls = []

    def resolve(spec):
        calls.append(spec)
        return path

    monkeypatch.setattr(manifest_palette, "download_archive", resolve)

    (entry,) = manifest_palette.load_manifest().entries
    assert entry.source_name == "POV_123_sent01.wav"
    assert calls == [ARCHIVE]


def test_sourcing_summary_requires_attribution_for_palette_redistribution() -> None:
    source = Path(__file__).resolve().parents[2] / "benchmarks/validation/CORPUS_SOURCING.md"
    row = next(line for line in source.read_text().splitlines() if line.startswith("| Palette of "))

    assert "attribution" in row.split("|")[5]
