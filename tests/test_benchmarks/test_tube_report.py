"""Tube-truth report summaries on hand-built rows."""

import pytest

from benchmarks.tube.report import render_markdown, summarize_speakers, summarize_static


def _static_row(f1_measured: float, dispersion: float) -> dict[str, object]:
    truth = {"f1": 500.0, "f2": 1500.0, "f3": 2500.0, "f4": 3500.0}
    return {
        "quality": "modal",
        "f0_hz": 120.0,
        "true": truth,
        "true_dispersion_hz": 1000.0,
        "measured": truth | {"f1": f1_measured},
        "dispersion_hz": dispersion,
    }


def test_static_summary_reports_percent_error_per_f0_band() -> None:
    rows = [_static_row(510.0, 1050.0), _static_row(490.0, 950.0), _static_row(525.0, 1100.0)]
    rows.append(_static_row(510.0, 1050.0) | {"dispersion_hz": None})
    rows.append({"quality": "modal", "f0_hz": 120.0, "true": rows[0]["true"], "failure": "x"})

    (line,) = summarize_static(rows)

    assert line["f0_band_hz"] == "90-160"
    assert (line["renders"], line["failed"], line["dispersion_count"]) == (5, 1, 3)
    # The fourth render has a measurable F1 but no dispersion.
    assert line["f1_median_abs_percent"] == pytest.approx(2.0)
    assert line["f2_median_abs_percent"] == pytest.approx(0.0)
    assert line["dispersion_median_percent"] == pytest.approx(5.0)
    assert line["dispersion_p95_abs_percent"] == pytest.approx(9.5)


def _sentence_row(length_cm: float, dispersion: float, sentence: int) -> dict[str, object]:
    return {
        "quality": "breathy",
        "f0_hz": 220.0,
        "speaker_id": f"speaker-{length_cm}",
        "sentence": sentence,
        "length_cm": length_cm,
        "dispersion_hz": dispersion,
        "vtl_cm": length_cm + 1.0,
    }


def test_speaker_summary_measures_how_dispersion_follows_tract_scale() -> None:
    # Scales 1, 1.25 and 1.4; dispersion = 1000 * scale ** 0.5, so the slope is 0.5.
    rows = [
        _sentence_row(length, dispersion, sentence)
        for length, dispersion in ((17.5, 1000.0), (14.0, 1118.034), (12.5, 1183.216))
        for sentence in (0, 1)
    ]

    (line,) = summarize_speakers(rows)

    assert (line["speakers"], line["sentences"]) == (3, 6)
    assert line["scale_slope"] == pytest.approx(0.5, abs=1e-4)
    assert line["within_speaker_sd_percent"] == pytest.approx(0.0, abs=1e-9)
    assert line["vtl_minus_length_median_cm"] == pytest.approx(1.0)


def test_within_speaker_spread_is_the_pooled_log_sd_across_sentences() -> None:
    # Each speaker reads 1000 and 1020: log SD = ln(1.02) / sqrt(2) = 1.400 %.
    rows = [
        _sentence_row(length, dispersion, sentence)
        for length in (17.5, 14.0, 12.5)
        for sentence, dispersion in enumerate((1000.0, 1020.0))
    ]

    (line,) = summarize_speakers(rows)

    assert line["within_speaker_sd_percent"] == pytest.approx(1.400, abs=1e-3)


def test_markdown_carries_one_line_per_summary_row() -> None:
    static = summarize_static([_static_row(510.0, 1050.0)])
    # Dispersion in proportion to 17.5 cm / length: slope 1. A flat dispersion has slope 0 only
    # to rounding, which can come out as a tiny negative and print as -0.00.
    spoken = summarize_speakers(
        [
            _sentence_row(length, 1000.0 * 17.5 / length, s)
            for length in (17.5, 14.0, 12.5)
            for s in (0, 1)
        ]
    )

    table = render_markdown(static, spoken)

    assert "| modal | 90-160 | 1 | 0 | 2.0 (2.0) |" in table
    assert "| breathy | 220 | 3 | 6 | 1.00 | 0.0 | +1.00 |" in table
