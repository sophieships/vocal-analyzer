"""The AVID report: pitch cells, paired paragraph deltas and the rendered tables."""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from benchmarks.validation import avid, avid_report


def test_metric_deltas_drop_only_missing_metric_pairs() -> None:
    segment = avid.Segment("test.wav", 1, "female", 1, "para", 1, "normal")
    rows = [
        avid_report.ParagraphRow(segment, 1200.0, 5.0, None),
        avid_report.ParagraphRow(replace(segment, intensity="loud"), 1250.0, 7.0, 3.0),
        avid_report.ParagraphRow(replace(segment, speaker=2), 1300.0, 9.0, 2.0),
        avid_report.ParagraphRow(replace(segment, speaker=2, intensity="loud"), 1250.0, 13.0, 3.0),
    ]
    assert avid_report.paired_deltas(rows, "loud", 0) == [50.0, -50.0]
    assert avid_report.paired_deltas(rows, "loud", 1) == [2.0, 4.0]
    assert avid_report.paired_deltas(rows, "loud", 2) == [1.0]
    assert avid_report.bootstrap([2.0, 4.0]) == (2.0, 4.0)


def test_pitch_pool_uses_reference_masks_and_shared_metrics() -> None:
    segment = avid.Segment("test.wav", 1, "female", 1, "sen", 1, "loud")
    row = avid_report.PitchRow(
        segment,
        np.array([260.0, 260.0, 0.0, np.nan]),
        np.array([130.0, 263.0, 0.0, 150.0]),
        0,
        100,
        1,
    )
    assert avid_report.pitch_line("female loud", [row]) == (
        "| female loud | 1 | 1 | 4 | 3 | 2 | 50.00 | 3.00 | 100.00 |"
    )


def test_pitch_cells_follow_the_same_high_f0_women_at_all_efforts() -> None:
    rows = []
    for speaker, pitches in [(1, [220, 230, 260, 240]), (2, [170, 200, 240, 280])]:
        for effort, f0 in zip(avid.INTENSITIES, pitches, strict=True):
            segment = avid.Segment("test.wav", speaker, "female", 1, "sen", 1, effort)
            track = np.array([float(f0)])
            rows.append(avid_report.PitchRow(segment, track, track, 0, 1, 0))

    high = [cell for label, cell in avid_report.pitch_cells(rows) if "250 Hz" in label]

    assert [[(row.segment.speaker, row.segment.intensity) for row in cell] for cell in high] == [
        [(1, effort)] for effort in avid.INTENSITIES
    ]


def test_the_report_lists_every_pitch_cell_and_each_paired_delta() -> None:
    segment = avid.Segment("test.wav", 1, "female", 1, "sen", 1, "loud")
    pitch = [
        avid_report.PitchRow(
            segment,
            np.array([260.0, 260.0, 0.0, np.nan]),
            np.array([130.0, 263.0, 0.0, 150.0]),
            0,
            100,
            1,
        )
    ]
    paragraph = replace(segment, task="para", intensity="normal")
    paragraphs = [
        avid_report.ParagraphRow(paragraph, 1200.0, 5.0, None),
        avid_report.ParagraphRow(replace(paragraph, intensity="loud"), 1250.0, 7.0, 3.0),
        avid_report.ParagraphRow(replace(paragraph, speaker=2), 1300.0, 9.0, 2.0),
        avid_report.ParagraphRow(
            replace(paragraph, speaker=2, intensity="loud"), 1250.0, 13.0, 3.0
        ),
    ]

    lines = avid_report.render(pitch, paragraphs).splitlines()

    assert "| female loud | 1 | 1 | 4 | 3 | 2 | 50.00 | 3.00 | 100.00 |" in lines
    assert (
        "| female loud, loud EGG mean >250 Hz | 1 | 1 | 4 | 3 | 2 | 50.00 | 3.00 | 100.00 |"
    ) in lines
    assert "| female soft, loud EGG mean >250 Hz | 0 | 0 | 0 | 0 | 0 | - | - | - |" in lines
    assert "| female very loud, loud EGG mean >250 Hz | 0 | 0 | 0 | 0 | 0 | - | - | - |" in lines
    assert "| male soft | 0 | 0 | 0 | 0 | 0 | - | - | - |" in lines
    assert "| all | loud | Dispersion (Hz) | 2 | +0.00 | -50.00 to +50.00 |" in lines
    assert "| female | loud | CPPS (dB) | 2 | +3.00 | +2.00 to +4.00 |" in lines
    assert "| all | loud | H1\\*-H2\\* (dB) | 1 | +1.00 | - |" in lines
    assert "| male | soft | Dispersion (Hz) | 0 | - | - |" in lines
