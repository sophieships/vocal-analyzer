import re
import tarfile
from pathlib import Path

import parselmouth
import pytest

from benchmarks import archive_cache, passage_vowels
from benchmarks.manifest_public import cmu_arctic_archive
from benchmarks.transfer import hash_file
from tests.helpers.streaming_audio import vowel_like_harmonic


@pytest.fixture
def audio(tmp_path: Path) -> Path:
    fixture = vowel_like_harmonic(duration_s=1.2, f0_hz=180.0, formants_hz=(550.0, 1700.0, 2700.0))
    audio = tmp_path / "arctic_a0001.wav"
    parselmouth.Sound(fixture.samples.astype(float), fixture.sample_rate_hz).save(str(audio), "WAV")
    return audio


def test_sample_pairs_burg_and_harmonics_only_for_stressed_vowels(audio: Path) -> None:
    text = """name syl ; stress 0 ;
name syl ; stress 1 ;
name eh ; end 0.4 ;
name ah ; end 0.9 ;
"""

    [(label, (f1, f2, f3), hz, levels)] = passage_vowels.sample(audio, text)

    assert label == "ah"
    assert 0 < f1 < f2 < f3
    assert hz[levels.argmax()] == pytest.approx(540.0, abs=1)


def test_report_pools_five_stressed_tokens_from_a_cached_archive(
    audio: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    utt = audio.with_suffix(".utt")
    utt.write_text(
        "name syl ; stress 1 ;\n" * 5
        + "name syl ; stress 0 ;\n"
        + "".join(f"name ah ; end {end} ;\n" for end in (0.2, 0.4, 0.6, 0.8, 1.0, 1.2))
    )
    path = audio.parent / "cmu_slt.tar.bz2"
    with tarfile.open(path, "w:bz2") as archive:
        archive.add(audio, f"wav/{audio.name}")
        archive.add(utt, f"utt/{utt.name}")
    spec = cmu_arctic_archive("slt", hash_file(path, "sha256"))
    monkeypatch.setattr(archive_cache, "DOWNLOADS_DIR", audio.parent)
    monkeypatch.setattr(passage_vowels, "ARCHIVES", {"cmu_slt": spec})

    passage_vowels.main()

    header, row = capsys.readouterr().out.splitlines()
    assert header == "vowel tokens Burg_Hz envelope_Hz"
    assert row.startswith("ah 5 ")
    burg, envelope = re.findall(r"\[([^\]]+)\]", row)
    assert list(map(int, burg.split())) == pytest.approx([550, 1700, 2700], rel=0.1)
    assert list(map(int, envelope.split())) == pytest.approx([550, 1700, 2700], abs=30)
