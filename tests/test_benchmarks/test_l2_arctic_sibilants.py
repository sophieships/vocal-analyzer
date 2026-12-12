from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import parselmouth
import pytest

from benchmarks.validation.l2_arctic_sibilants import run


def write_utterance(
    speaker: Path, sound: parselmouth.Sound, intervals: list[tuple[float, float, str]]
) -> None:
    (speaker / "wav").mkdir(parents=True)
    (speaker / "annotation").mkdir()
    sound.save(str(speaker / "wav" / "arctic_a0001.wav"), "WAV")
    grid = [
        'File type = "ooTextFile"',
        'Object class = "TextGrid"',
        "xmin = 0",
        "xmax = 0.8",
        "tiers? <exists>",
        "size = 1",
        "item []:",
        "    item [1]:",
        '        class = "IntervalTier"',
        '        name = "phones"',
        "        xmin = 0",
        "        xmax = 0.8",
        f"        intervals: size = {len(intervals)}",
    ]
    for index, (start, end, label) in enumerate(intervals, start=1):
        grid.extend(
            [
                f"        intervals [{index}]:",
                f"            xmin = {start}",
                f"            xmax = {end}",
                f'            text = "{label}"',
            ]
        )
    (speaker / "annotation" / "arctic_a0001.TextGrid").write_text("\n".join(grid), encoding="utf-8")


def test_corrected_phones_report_sh_without_producing_a_gated_measurement(tmp_path: Path) -> None:
    rate = 44_100
    # Equal-width noise bands centered at 6 and 14 kHz. Their combined center is
    # near 10 kHz, while only the first band survives the 16 kHz resampling.
    noise = np.random.default_rng(17).standard_normal(round(0.8 * rate))
    freqs = np.fft.rfftfreq(len(noise), d=1 / rate)
    spectrum = np.fft.rfft(noise)
    bands = ((freqs >= 5500) & (freqs <= 6500)) | ((freqs >= 13_500) & (freqs <= 14_500))
    spectrum[~bands] = 0
    sound = parselmouth.Sound(0.25 * np.fft.irfft(spectrum, n=len(noise)), sampling_frequency=rate)
    corpus = tmp_path / "corpus"
    write_utterance(
        corpus / "TXHC",
        sound,
        [
            (0, 0.2, "Z,S_,s"),
            (0.2, 0.4, "S,sil,d"),
            (0.4, 0.6, "sil,SH*,a"),
            (0.6, 0.7, "AH0"),
            (0.7, 0.8, "CH"),
        ],
    )
    write_utterance(corpus / "LXC", sound, [(0, 0.8, "SH")])

    out = tmp_path / "out"
    run(corpus, out)
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))

    overall = next(row for row in report["coverage"] if row["group"] == "All")
    assert overall["reference_tokens"] == {"s": 1, "ʃ": 2}
    assert overall["reference_frames"] == {
        "s": 19,
        "ʃ": 98,
        "other_sibilants": 9,
        "non_sibilants": 10,
    }
    assert overall["detected_frames"]["ʃ"] > 0
    assert overall["detected_frames"]["non_sibilants"] > 0
    assert overall["missing_outputs"] == 1
    assert 0 < overall["precision"] < overall["recall"]
    assert overall["speakers"] == 2

    sh_cog = next(
        row
        for row in report["moments"]
        if row["group"] == "All"
        and row["phone"] == "ʃ"
        and row["moment"] == "Center of gravity (Hz)"
    )
    assert sh_cog["analysis"] == pytest.approx(6000, abs=100)
    assert sh_cog["native"] == pytest.approx(10_000, abs=500)
    assert sh_cog["delta"] == pytest.approx(4000, abs=500)
    assert sh_cog["speakers"] == 2
    assert sh_cog["tokens"] == 2
    assert sh_cog["interval"] == pytest.approx([4000, 4000], abs=500)

    rows = {row["speaker"]: row for row in report["utterances"]}
    assert rows["LXC"]["has_gated_output"] is False
    assert rows["TXHC"]["has_gated_output"] is True
    assert "| All | /ʃ/ diagnostic | Center of gravity (Hz) |" in (out / "report.md").read_text(
        encoding="utf-8"
    )
