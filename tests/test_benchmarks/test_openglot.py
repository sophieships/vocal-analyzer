"""OPENGLOT fixtures are authored here and require no corpus cache or network."""

from io import BytesIO
from zipfile import ZipFile

import numpy as np
import parselmouth
import pytest
from scipy.io import wavfile

from benchmarks.validation import openglot
from benchmarks.validation.openglot_report import (
    h1_h2_difference,
    measure_leg,
    measure_row,
    source_frequency,
)
from benchmarks.validation.openglot_tables import render_tables


@pytest.mark.parametrize(
    ("repository", "name", "vowel", "f0_hz", "phonation", "model"),
    [
        ("I", "vowels/O_whispery_340Hz.wav", "o", 340, "whispery", None),
        ("II", "Female_U_294Hz_medium.wav", "u", 294, "medium", "female"),
        ("II", "Male_I_82Hz_small.wav", "i", 82, "small", "male"),
        ("III", "Female_A/Female_A_490Hz.wav", "a", 490, None, "female"),
    ],
)
def test_index_preserves_filename_metadata(repository, name, vowel, f0_hz, phonation, model):
    row = openglot.parse_stimulus(repository, name)
    assert (row["vowel"], row["nominal_f0_hz"], row["phonation"], row["model"]) == (
        vowel,
        f0_hz,
        phonation,
        model,
    )


def _wav(samples, rate):
    data = BytesIO()
    wavfile.write(data, rate, samples)
    return data.getvalue()


def test_female_model_reads_only_pressure_and_flow_and_crops_segment_d():
    rate = 44_100
    samples = np.full((rate, 3), (100, 200, 300), dtype=np.int16)
    samples[round(0.70 * rate) : round(0.90 * rate)] *= -1
    with ZipFile(BytesIO(), "w") as archive:
        member = "Female_I_220Hz_large.wav"
        archive.writestr(member, _wav(samples, rate))
        (row,) = openglot.index_stimuli(archive, "II", 1)
        pressure, flow = openglot.read_pair(archive, row)
    assert row["phonation"] == "large" and row["nominal_f0_hz"] == 220
    assert pressure.n_channels == flow.n_channels == 1
    assert pressure.get_total_duration() == pytest.approx(0.2)
    np.testing.assert_array_equal(pressure.values, -100 / 32768)
    np.testing.assert_array_equal(flow.values, -200 / 32768)


def test_natural_mic_is_distinguished_from_the_egg_and_video():
    rate = 44_100
    with ZipFile(BytesIO(), "w") as archive:
        member = "F03_breathy_high_mic.wav"
        archive.writestr(member, _wav(np.full(rate // 5, 100, dtype=np.int16), rate))
        archive.writestr("F03_breathy_high_EGG.wav", b"companion, never decoded")
        with pytest.raises(ValueError, match="Incomplete OPENGLOT IV trio"):
            openglot.index_stimuli(archive, "IV", 1)
        archive.writestr("F03_breathy_high.avi", b"companion, never decoded")
        (row,) = openglot.index_stimuli(archive, "IV", 1)
        pressure, source = openglot.read_pair(archive, row)
    assert row["nominal_f0_hz"] is None
    assert (row["phonation"], row["model"], row["register"]) == ("breathy", "female", "high")
    assert row["egg_member"] == "F03_breathy_high_EGG.wav"
    assert row["video_member"] == "F03_breathy_high.avi"
    assert source is None
    np.testing.assert_array_equal(pressure.values, 100 / 32768)


def _tone(rate, f0, h2_scale):
    phase = np.arange(rate // 5) * (2 * np.pi * f0 / rate)
    return np.sin(phase) + h2_scale * np.sin(2 * phase)


def test_transfer_uses_frequency_weighted_source_harmonics():
    rate = 16_000
    f0 = 180
    source = parselmouth.Sound(_tone(rate, f0, 0.25), rate)
    mic = parselmouth.Sound(_tone(rate, f0, 1.0), rate)
    assert source_frequency(source, 175) == pytest.approx(180, abs=1)
    leg = measure_leg(mic, source, f0)
    assert leg["cpps_in_band"]
    assert leg["source"]["flow_h1_h2_db"] == pytest.approx(12.0412, abs=0.001)
    assert leg["source"]["h1_h2_db"] == pytest.approx(6.0206, abs=0.001)
    assert leg["projected_pressure_h1_h2_db"] == pytest.approx(0.0, abs=0.001)
    assert leg["observed_transfer_h1_h2_db"] == pytest.approx(-6.0206, abs=0.001)
    assert h1_h2_difference(source, 4_000) is None


@pytest.mark.parametrize(
    ("repository", "rate", "name", "nominal_hz", "source_hz", "analysis_rate", "cpps_in_band"),
    [
        ("I", 8_000, "A_normal_360Hz.wav", 360, 347.826, 8_000, False),
        ("III", 44_100, "Male_A_220Hz.wav", 220, 228.497, 16_000, True),
    ],
)
def test_rate_comparison_measures_source_f0(
    repository, rate, name, nominal_hz, source_hz, analysis_rate, cpps_in_band
):
    samples = np.column_stack((_tone(rate, source_hz, 1.0), _tone(rate, source_hz, 0.25)))
    with ZipFile(BytesIO(), "w") as archive:
        archive.writestr(name, _wav((8_000 * samples).astype(np.int16), rate))
        (stimulus,) = openglot.index_stimuli(archive, repository, 1)
        row = measure_row(archive, stimulus)

    assert row["nominal_f0_hz"] == nominal_hz
    assert row["source_f0_hz"] == pytest.approx(source_hz, abs=0.01)
    assert row["native"]["rate_hz"] == rate
    assert row["analysis"]["rate_hz"] == analysis_rate
    for leg in (row["native"], row["analysis"]):
        assert leg["cpps_in_band"] is cpps_in_band
        assert leg["source"]["h1_h2_db"] == pytest.approx(6.0206, abs=0.01)
        assert leg["observed_transfer_h1_h2_db"] == pytest.approx(-6.0206, abs=0.01)
    hammarberg = row["analysis"]["pressure"]["hammarberg_index_db"]
    assert (hammarberg is None) == (repository == "I")


@pytest.mark.parametrize(
    ("nominal_hz", "source_gain", "in_band"),
    [
        pytest.param(330, 1, True, id="exact-ceiling"),
        pytest.param(340, 0, False, id="silent-source"),
    ],
)
def test_paired_cpps_requires_source_f0_in_the_inclusive_band(nominal_hz, source_gain, in_band):
    rate = 44_100
    # Repeating this period makes the quantized source exactly periodic at 330 Hz.
    phase = np.arange(1470) * (2 * np.pi * 11 / 1470)
    pressure = 8_000 * (np.sin(phase) + np.sin(2 * phase))
    source = 8_000 * source_gain * (np.sin(phase) + 0.25 * np.sin(2 * phase))
    samples = np.tile(np.column_stack((pressure, source)).astype(np.int16), (6, 1))
    with ZipFile(BytesIO(), "w") as archive:
        member = f"Male_A_{nominal_hz}Hz.wav"
        archive.writestr(member, _wav(samples, rate))
        row = measure_row(archive, openglot.parse_stimulus("III", member))

    if in_band:
        assert row["source_f0_hz"] == pytest.approx(330, abs=0.0001)
    else:
        assert row["source_f0_hz"] is None
    for leg in (row["native"], row["analysis"]):
        assert leg["pressure"]["f0_hz"] == pytest.approx(330, abs=0.1)
        assert leg["cpps_in_band"] is in_band


def _row(repository, name, rate_hz, pressure, source, observed_transfer=None):
    leg = openglot.MeasurementLeg(
        rate_hz=rate_hz,
        pressure=pressure,
        source=source,
        cpps_in_band=True,
        observed_transfer_h1_h2_db=observed_transfer,
    )
    return openglot.MeasurementRow(
        **openglot.parse_stimulus(repository, name),
        source_f0_hz=200.0,
        duration_s=0.2,
        native=leg,
        analysis=leg,
    )


def _section(tables, heading):
    return tables.split(f"## {heading}", 1)[1].split("##", 1)[0]


def test_periodicity_and_tilt_aggregates_keep_ltas_fit_bands_separate():
    rows = [
        _row(
            repository,
            name,
            rate_hz,
            {"spectral_slope_db_per_oct": pressure_slope},
            {"spectral_slope_db_per_oct": -10.0},
        )
        for repository, name, rate_hz, pressure_slope in (
            ("I", "A_normal_200Hz.wav", 8_000, -6.0),
            ("II", "Female_A_220Hz_medium.wav", 16_000, -11.0),
            ("III", "Male_A_200Hz.wav", 16_000, 30.0),
        )
    ]

    descriptors = _section(render_tables(rows), "Pressure and source")
    aggregates = [line for line in descriptors.splitlines() if line.startswith("| All |")]
    assert len(aggregates) == 2
    assert "100-4000" in aggregates[0] and "-6.00 / -10.00 / 4.00 (1)" in aggregates[0]
    assert "100-5000" in aggregates[1] and "-11.00 / -10.00 / -1.00 (1)" in aggregates[1]
    assert "| III | - | 200 | - | 100-5000 | " in descriptors


def test_source_agreement_scores_against_the_derivative_and_leaves_out_iii():
    def harmonics(raw, corrected, derivative, flow, observed_transfer):
        return {
            "pressure": {"raw_h1_h2_db": raw, "corrected_h1_h2_db": corrected},
            "source": {"h1_h2_db": derivative, "flow_h1_h2_db": flow},
            "observed_transfer": observed_transfer,
        }

    rows = [
        _row(repository, name, rate_hz, **harmonics(*values))
        for repository, name, rate_hz, values in (
            ("I", "A_normal_200Hz.wav", 8_000, (10.0, 8.0, 5.0, 11.0, 1.0)),
            ("II", "Female_A_220Hz_medium.wav", 16_000, (2.0, 1.0, 2.0, 8.0, -0.5)),
            ("III", "Male_A_200Hz.wav", 16_000, (40.0, 40.0, -20.0, -14.0, 0.0)),
        )
    ]

    agreement = _section(render_tables(rows), "Harmonic agreement")
    # Errors against the derivative: raw 5 and 0, corrected 3 and -1; against flow
    # -3 and -7; applied minus observed transfer 2 - 1 = 1 and 1 + 0.5 = 1.5.
    assert "| I-II | All | All | All | 2/2 | 2.50 | 1.00 | 2.00 | 5.00 | 1.25 |" in agreement
    assert "| I | All | All | All | 1/1 | 5.00 | 3.00 | 3.00 | 3.00 | 1.00 |" in agreement
    assert "| II | All | All | All | 1/1 | 0.00 | -1.00 | 1.00 | 7.00 | 1.50 |" in agreement
    assert "| III |" not in agreement


def _two_rate_row(
    repository, name, native, analysis, *, analysis_cpps_in_band=True, native_cpps_in_band=True
):
    return openglot.MeasurementRow(
        **openglot.parse_stimulus(repository, name),
        source_f0_hz=None,
        duration_s=0.2,
        native=openglot.MeasurementLeg(rate_hz=44_100, cpps_in_band=native_cpps_in_band, **native),
        analysis=openglot.MeasurementLeg(
            rate_hz=16_000, cpps_in_band=analysis_cpps_in_band, **analysis
        ),
    )


def test_rate_comparison_reports_analysis_minus_native_and_skips_out_of_band_cpps():
    rows = [
        _two_rate_row(
            "II",
            "Female_A_220Hz_medium.wav",
            {
                "pressure": {"raw_h1_h2_db": 4.0, "corrected_h1_h2_db": 3.0, "cpps_db": 10.0},
                "source": {"h1_h2_db": 2.0},
            },
            {
                "pressure": {"raw_h1_h2_db": 4.5, "corrected_h1_h2_db": 3.25, "cpps_db": 10.25},
                "source": {"h1_h2_db": 2.0},
            },
        ),
        _two_rate_row(
            "II",
            "Female_I_220Hz_medium.wav",
            {
                "pressure": {"raw_h1_h2_db": 6.0, "corrected_h1_h2_db": 5.0, "cpps_db": 12.0},
                "source": {"h1_h2_db": 3.0},
            },
            {
                "pressure": {"raw_h1_h2_db": 7.0, "corrected_h1_h2_db": 5.75, "cpps_db": 20.0},
                "source": {"h1_h2_db": 3.0},
            },
            analysis_cpps_in_band=False,
        ),
        _two_rate_row(
            "II",
            "Female_U_220Hz_medium.wav",
            {
                "pressure": {"raw_h1_h2_db": 5.0, "corrected_h1_h2_db": 4.0, "cpps_db": 11.0},
                "source": {"h1_h2_db": 1.0},
            },
            {
                "pressure": {"raw_h1_h2_db": 3.5, "corrected_h1_h2_db": 4.0, "cpps_db": 11.5},
                "source": {"h1_h2_db": 1.0},
            },
            native_cpps_in_band=False,
        ),
        _two_rate_row(
            "IV",
            "F01_normal_low_mic.wav",
            {"pressure": {"raw_h1_h2_db": 8.0}},
            {"pressure": {"raw_h1_h2_db": 8.5}},
        ),
    ]

    shifts = _section(render_tables(rows), "Analysis rate minus native rate")
    # Raw shifts 0.5, 1.0 and -1.5 (median 0.5, largest size 1.5); corrected 0.25, 0.75
    # and 0. The second clip's CPPS is out of band at the analysis rate and the third
    # clip's at the native rate, so only the first clip's 0.25 dB CPPS shift counts.
    assert "| II | pressure | Raw H1-H2 (dB) | 3 | 0.50 | 1.50 |" in shifts
    assert "| II | pressure | Corrected H1-H2 (dB) | 3 | 0.25 | 0.75 |" in shifts
    assert "| II | pressure | CPPS (dB) | 1 | 0.25 | 0.25 |" in shifts
    assert "| II | source | Derivative H1-H2 (dB) | 3 | 0.00 | 0.00 |" in shifts
    assert "| IV | pressure | Raw H1-H2 (dB) | 1 | 0.50 | 0.50 |" in shifts
    assert "| IV | source |" not in shifts


def test_natural_vowel_table_groups_iv_by_cohort_phonation_and_register():
    def natural(name, f0, raw, corrected, cpps, in_band=True):
        def leg(rate_hz, offset):
            return openglot.MeasurementLeg(
                rate_hz=rate_hz,
                cpps_in_band=in_band,
                pressure={
                    "f0_hz": f0 + offset,
                    "raw_h1_h2_db": raw + offset,
                    "corrected_h1_h2_db": corrected + offset,
                    "cpps_db": cpps + offset,
                },
            )

        # The native leg is 100 higher everywhere, so a table that read it would show it.
        return openglot.MeasurementRow(
            **openglot.parse_stimulus("IV", name),
            source_f0_hz=None,
            duration_s=1.0,
            native=leg(44_100, 100.0),
            analysis=leg(16_000, 0.0),
        )

    rows = [
        natural("F01_normal_low_mic.wav", 200.0, 8.0, 6.0, 15.0),
        natural("F02_normal_low_mic.wav", 220.0, 10.0, 7.0, 17.0),
        natural("M01_breathy_high_mic.wav", 180.0, 4.0, 3.0, 30.0, in_band=False),
    ]

    table = _section(render_tables(rows), "Repository IV natural vowels")
    empty = "- (0) | - (0) | - (0) | - (0) |"
    # Medians: F0 200 of (200, 220, 180), raw 8, corrected 6; CPPS 16 over the two
    # in-band clips. The male clip's CPPS is out of band, so its cell is empty.
    assert f"| All | All | All | 3 | 200.00 (3) | 8.00 (3) | 6.00 (3) | 16.00 (2) | {empty}" in (
        table
    )
    assert (
        f"| female | normal | low | 2 | 210.00 (2) | 9.00 (2) | 6.50 (2) | 16.00 (2) | {empty}"
        in (table)
    )
    assert f"| male | breathy | high | 1 | 180.00 (1) | 4.00 (1) | 3.00 (1) | - (0) | {empty}" in (
        table
    )
