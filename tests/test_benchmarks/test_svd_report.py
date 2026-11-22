from __future__ import annotations

import pytest

from benchmarks.validation import svd_report


def _result(session: str, task: str, task_class: str, sex: str, metrics: dict) -> dict:
    return {
        "entry_id": f"svd-{session}-{task}",
        "metadata": {
            "reference_source": {
                "session": session,
                "task": task,
                "task_class": task_class,
                "sex": sex,
                "age_band": "18-29",
            }
        },
        "result": {"pitch_reference": {"metrics": metrics}},
    }


def _metrics(frames: int, voiced: int, mutual: int, octave: int, gross: int, agree: int) -> dict:
    return {
        "frame_count": frames,
        "masked_frames": 10,
        "reference_voiced_frames": voiced,
        "mutually_voiced_frames": mutual,
        "vuv_agreement": round(agree / frames, 6),
        "missing_rate": round((voiced - mutual) / voiced, 6),
        "octave_error_rate": round(octave / mutual, 6),
        "gross_pitch_error_rate": round(gross / mutual, 6),
    }


RESULTS = [
    _result("1", "i_h", "high", "female", _metrics(100, 100, 90, 30, 33, 90)),
    _result("1", "i_lhl", "glide", "female", _metrics(80, 80, 80, 0, 2, 80)),
    _result("2", "i_h", "high", "female", _metrics(150, 150, 150, 0, 0, 150)),
    _result("3", "a_h", "high", "male", _metrics(120, 120, 117, 3, 3, 117)),
]


def test_high_vowel_octave_rate_pools_frames_by_sex() -> None:
    report = svd_report.build_report(svd_report.report_rows(RESULTS))

    female = report["high_vowels"]["by_sex"]["female"]
    # 30 octave frames over 90 + 150 mutually voiced frames.
    assert female["octave_error_rate"] == pytest.approx(30 / 240)
    assert female["rows"] == 2 and female["sessions"] == 2
    assert female["rows_with_octave_error"] == 1
    male = report["high_vowels"]["by_sex"]["male"]
    assert male["octave_error_rate"] == pytest.approx(3 / 117)


def test_voicing_groups_report_agreement_and_masked_share() -> None:
    report = svd_report.build_report(svd_report.report_rows(RESULTS))

    female_high = report["voicing"]["high:female"]
    # 240 agreeing frames of 250 unmasked; 20 masked of 270 frames in all.
    assert female_high["vuv_agreement"] == pytest.approx(240 / 250)
    assert female_high["masked_share"] == pytest.approx(20 / 270)
    assert female_high["missing_rate"] == pytest.approx(10 / 250)


def test_session_interval_spans_the_session_rates() -> None:
    rows = svd_report.report_rows(RESULTS[0:1] + RESULTS[2:3])

    low, high = svd_report.session_interval(rows, "octave_error_rate")

    # Resamples hold session 1 twice (60/180), each session once (30/240) or
    # session 2 twice (0/300); the interval runs from the last to the first.
    assert low == 0.0
    assert high == pytest.approx(60 / 180)


def test_single_session_has_no_interval() -> None:
    rows = svd_report.report_rows(RESULTS[0:1])

    assert svd_report.session_interval(rows, "octave_error_rate") is None


def test_markdown_lists_each_group_with_its_row_count() -> None:
    markdown = svd_report.render_markdown(svd_report.build_report(svd_report.report_rows(RESULTS)))

    assert "| female | 2 | 2 | 250 | 12.50% |" in markdown
    assert "| glide:female | 1 | 1 | 80 | 100.00% |" in markdown
