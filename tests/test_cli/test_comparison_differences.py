"""What each row of ``vocal-analyzer compare`` says about two recordings.

The first recording is on the left, the second on the right, and Change is the
second minus the first. Every measurement below has its own value, so a row that
read a neighbouring measurement, or one recording twice, prints a wrong number.
"""

from __future__ import annotations

import dataclasses

import pytest

from tests.test_cli.test_display import _make_result
from vocal_analyzer.cli.comparison import render_comparison
from vocal_analyzer.cli.display import console
from vocal_analyzer.engine.method_versions import ANALYSIS_METHOD_VERSIONS
from vocal_analyzer.models.profiles import VoiceGoalProfile, profile_for, resolve_goal_profile
from vocal_analyzer.models.results import AnalysisResult, HarmonicityResult, VoiceQualityResult


def _recording(
    *,
    pitch: tuple[float, float, float, float],
    formants: tuple[float, float, float],
    dispersion: float = 1000.0,
    tract_length: float = 17.5,
    tilt: float | None = 2.0,
    hnr: float | None = 20.0,
    cpps: float | None = 14.0,
    h1_a3: float = 7.0,
) -> AnalysisResult:
    """A saved analysis; ``pitch`` is mean, median, range (Hz) and spread (semitones).

    Tract length is 17500 / dispersion, which a stored analysis must satisfy.
    """
    result = _make_result()
    mean, median, pitch_range, semitones = pitch
    result.pitch = dataclasses.replace(
        result.pitch, mean=mean, median=median, range=pitch_range, std_dev_semitones=semitones
    )
    f1, f2, f3 = formants
    assert result.formants.whole_recording is not None
    result.formants.whole_recording = dataclasses.replace(
        result.formants.whole_recording,
        f1_median=f1,
        f2_median=f2,
        f3_median=f3,
        formant_dispersion_hz=dispersion,
        vtl_cm=tract_length,
    )
    result.harmonicity = HarmonicityResult(mean_hnr_db=hnr)
    result.voice_quality = VoiceQualityResult(cpps_db=cpps, h1_a3_db=h1_a3)
    result.spectral_tilt = tilt
    return result


def _earlier(**changes: float | None) -> AnalysisResult:
    return _recording(
        pitch=(181.0, 180.0, 95.0, 3.0),
        formants=(500.0, 1500.0, 2700.0),
        **changes,  # type: ignore[arg-type]
    )


def _later(**changes: float | None) -> AnalysisResult:
    values: dict[str, float | None] = {
        "dispersion": 1250.0,
        "tract_length": 14.0,
        "tilt": 5.0,
        "hnr": 22.5,
        "cpps": 12.5,
        "h1_a3": 9.0,
        **changes,
    }
    return _recording(
        pitch=(207.0, 200.0, 110.0, 3.5),
        formants=(520.0, 1580.0, 2650.0),
        **values,  # type: ignore[arg-type]
    )


def _rows(
    monkeypatch: pytest.MonkeyPatch, first: AnalysisResult, second: AnalysisResult
) -> dict[str, tuple[str, str, str]]:
    """The printed table: first recording, second recording and change, by metric name."""
    monkeypatch.setattr(console, "_width", 140)
    with console.capture() as capture:
        render_comparison("first", first, "second", second)
    rows = {}
    for line in capture.get().splitlines():
        cells = [cell.strip() for cell in line.split("│")[1:-1]]
        if len(cells) == 4:
            rows[cells[0]] = (cells[1], cells[2], cells[3])
    return rows


def _change_markup(
    monkeypatch: pytest.MonkeyPatch,
    first: AnalysisResult,
    second: AnalysisResult,
    goal: VoiceGoalProfile,
) -> dict[str, str]:
    """The Change column with its colour markup, by metric name."""
    printed: list[object] = []
    monkeypatch.setattr(console, "print", lambda value=None: printed.append(value))
    render_comparison("first", first, "second", second, goal_profile=goal)
    table = next(item for item in printed if hasattr(item, "columns"))
    names, _, _, changes = (list(column._cells) for column in table.columns)
    return dict(zip(names, changes, strict=True))


def test_every_row_shows_both_recordings_and_second_minus_first(monkeypatch) -> None:
    assert _rows(monkeypatch, _earlier(), _later()) == {
        "Pitch (F0 median)": ("180.0 Hz", "200.0 Hz", "▲ +20.0 Hz"),
        "Pitch Range": ("95.0 Hz", "110.0 Hz", "▲ +15.0 Hz"),
        "Pitch Expressiveness": ("3.0 ST", "3.5 ST", "▲ +0.5 ST"),
        "Formant Dispersion": ("1000.0 Hz", "1250.0 Hz", "▲ +250.0 Hz"),
        "Spectral Tilt (H1-H2)": ("2.0 dB", "5.0 dB", "▲ +3.0 dB"),
        "Apparent tract length": ("17.5 cm", "14.0 cm", "▼ -3.5 cm"),
        "F1 median": ("500.0 Hz", "520.0 Hz", "▲ +20.0 Hz"),
        "F2 median": ("1500.0 Hz", "1580.0 Hz", "▲ +80.0 Hz"),
        "F3 median": ("2700.0 Hz", "2650.0 Hz", "▼ -50.0 Hz"),
        "HNR": ("20.0 dB", "22.5 dB", "▲ +2.5 dB"),
        "CPPS": ("14.0 dB", "12.5 dB", "▼ -1.5 dB"),
    }


def test_identical_recordings_show_no_rise_or_fall(monkeypatch) -> None:
    rows = _rows(monkeypatch, _earlier(), _earlier())

    assert len(rows) == 11
    assert {change.rsplit(" ", 1)[0] for _, _, change in rows.values()} == {"- 0.0"}


@pytest.mark.parametrize(
    ("second", "expected"),
    [
        (1.96, "- 0.0 dB"),  # -0.04 rounds to zero
        (2.04, "- 0.0 dB"),
        (1.94, "▼ -0.1 dB"),  # -0.06 rounds to -0.1
        (2.06, "▲ +0.1 dB"),
    ],
)
def test_a_difference_that_rounds_to_zero_is_no_change(monkeypatch, second, expected) -> None:
    rows = _rows(monkeypatch, _earlier(tilt=2.0), _later(tilt=second))

    assert rows["Spectral Tilt (H1-H2)"][2] == expected


def test_a_difference_that_rounds_to_zero_has_no_colour(monkeypatch) -> None:
    # 164.96 Hz is 0.04 Hz below the feminine target band and 165.0 Hz is its edge.
    changes = _change_markup(
        monkeypatch, _make_result(164.96), _make_result(165.0), profile_for("feminine_reference")
    )

    assert changes["Pitch (F0 median)"] == "[dim]- 0.0 Hz[/dim]"


def test_a_missing_measurement_is_never_a_number_or_a_change(monkeypatch) -> None:
    present, missing = _earlier(), _later(cpps=None, hnr=None)
    without_voice_quality = _later()
    without_voice_quality.voice_quality = None

    rows = _rows(monkeypatch, present, missing)
    assert rows["CPPS"] == ("14.0 dB", "—", "N/A")
    assert rows["HNR"] == ("20.0 dB", "unavailable", "N/A")
    swapped = _rows(monkeypatch, missing, present)
    assert swapped["CPPS"] == ("—", "14.0 dB", "N/A")
    assert swapped["HNR"] == ("unavailable", "20.0 dB", "N/A")
    assert _rows(monkeypatch, present, without_voice_quality)["CPPS"] == ("14.0 dB", "—", "N/A")
    assert _rows(monkeypatch, without_voice_quality, present)["CPPS"] == ("—", "14.0 dB", "N/A")


def test_a_measured_zero_is_a_value(monkeypatch) -> None:
    # H1-H2 can be exactly 0 dB, and it is negative for a pressed voice.
    rows = _rows(monkeypatch, _earlier(tilt=0.0), _later(tilt=-1.5))
    assert rows["Spectral Tilt (H1-H2)"] == ("0.0 dB", "-1.5 dB", "▼ -1.5 dB")
    rows = _rows(monkeypatch, _earlier(tilt=-1.5), _later(tilt=0.0))
    assert rows["Spectral Tilt (H1-H2)"] == ("-1.5 dB", "0.0 dB", "▲ +1.5 dB")


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        # Feminine target band 165-255 Hz.
        (240.0, 280.0, "[red]▲ +40.0 Hz[/red]"),  # inside, then 25 Hz above it
        (280.0, 260.0, "[green]▼ -20.0 Hz[/green]"),  # 25 Hz above, then 5 Hz above
        (180.0, 200.0, "[dim]▲ +20.0 Hz[/dim]"),  # inside both times
        (150.0, 160.0, "[green]▲ +10.0 Hz[/green]"),  # 15 Hz below, then 5 Hz below
    ],
)
def test_pitch_colour_follows_the_distance_to_the_target_band(
    monkeypatch, first, second, expected
) -> None:
    changes = _change_markup(
        monkeypatch, _make_result(first), _make_result(second), profile_for("feminine_reference")
    )

    assert changes["Pitch (F0 median)"] == expected


def test_resonance_colour_uses_the_resonance_band(monkeypatch) -> None:
    # Feminine target band 1175-1300 Hz: 175 Hz below it, then inside it.
    changes = _change_markup(monkeypatch, _earlier(), _later(), profile_for("feminine_reference"))

    assert changes["Formant Dispersion"] == "[green]▲ +250.0 Hz[/green]"


def test_no_colour_judgement_when_classification_is_off(monkeypatch) -> None:
    goal = resolve_goal_profile(profile_for("feminine_reference"), show_classification=False)

    changes = _change_markup(monkeypatch, _make_result(240.0), _make_result(280.0), goal)

    assert changes["Pitch (F0 median)"] == "[dim]▲ +40.0 Hz[/dim]"


@pytest.mark.parametrize(
    ("field", "row"),
    [
        ("pitch.median", "Pitch (F0 median)"),
        ("pitch.range", "Pitch Range"),
        ("pitch.std_dev_semitones", "Pitch Expressiveness"),
        ("formants.formant_dispersion_hz", "Formant Dispersion"),
        ("voice_quality.raw_h1_h2_db", "Spectral Tilt (H1-H2)"),
        ("formants.vtl_cm", "Apparent tract length"),
        ("harmonicity.mean_hnr_db", "HNR"),
        ("voice_quality.cpps_db", "CPPS"),
    ],
)
def test_a_changed_method_replaces_the_difference_on_its_own_row(monkeypatch, field, row) -> None:
    first, second = _earlier(), _later()
    first.analysis_method_version = dict(ANALYSIS_METHOD_VERSIONS)
    second.analysis_method_version = {**ANALYSIS_METHOD_VERSIONS, field: "another"}

    rows = _rows(monkeypatch, first, second)

    assert [name for name, cells in rows.items() if cells[2] == "Method changed"] == [row]


def test_whole_recording_formants_are_not_subtracted_from_per_vowel_ones(monkeypatch) -> None:
    # The same analysis version measures the two in different ways, so the
    # numbers stay visible but their difference means nothing.
    whole, per_vowel = _earlier(), _later()
    per_vowel.formants.whole_recording = None
    whole.analysis_method_version = dict(ANALYSIS_METHOD_VERSIONS)
    per_vowel.analysis_method_version = dict(ANALYSIS_METHOD_VERSIONS)

    rows = _rows(monkeypatch, whole, per_vowel)

    for row in ("F1 median", "F2 median", "F3 median"):
        assert rows[row][2] == "Method changed"
    assert rows["F1 median"][:2] == ("500.0 Hz", "515.0 Hz")
