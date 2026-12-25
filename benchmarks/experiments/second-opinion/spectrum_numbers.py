"""Second opinion on the long-term spectrum and the /s/ numbers.

The long-term numbers are checked against the exact line spectrum of a synthetic vowel.
The /s/ numbers are checked against the noise density the /s/ was built from.
"""

from __future__ import annotations

from functools import cache

import numpy as np
from app_numbers import analyze, clip, shown, sound_of
from parselmouth.praat import call, run
from report import Number, Row
from spectrum_reference import (
    Density,
    clip_spans,
    direct_moments,
    ltas_truth,
    moment_truth,
    peak_density,
    praat_ltas,
    praat_moments,
    second_ltas,
    sh_density,
    utterance,
    wavering,
)
from voices import RATE, vowel

LTAS_KEYS = ("alpha_ratio", "hammarberg_index", "spectral_slope")
MOMENTS = ("cog", "spread", "skewness", "kurtosis")
CLIPS = (("Public clip, WAV", "slt_wav"), ("Public clip, MP3", "slt_mp3"))


@cache
def _ltas_rows() -> dict[str, list[Row]]:
    rows: dict[str, list[Row]] = {key: [] for key in LTAS_KEYS}

    def add(case: str, samples: np.ndarray, rate: int, truth: dict[str, float]) -> None:
        app = shown(analyze(samples, rate))
        praat, second = praat_ltas(samples, rate), second_ltas(samples, rate)
        for key in LTAS_KEYS:
            rows[key].append(Row(case, truth.get(key), app.get(key), praat[key], second[key]))

    for f0 in (130, 210, 300, 400):
        voice = vowel(f0, "neutral_long", hnr_db=40)
        truth = ltas_truth(f0, "neutral_long", -6.0)
        add(f"Same tract, held at {f0} Hz", voice.samples, RATE, truth)
    voice = vowel(380, "a_high", hnr_db=40)
    add("An /a/ held at 380 Hz", voice.samples, RATE, ltas_truth(380, "a_high", -6.0))
    for center in (120, 220, 300):
        voice = vowel(wavering(center), "neutral_long", hnr_db=40)
        truth = {"spectral_slope": ltas_truth(200, "neutral_long", -6.0)["spectral_slope"]}
        add(f"Same tract, moving around {center} Hz", voice.samples, RATE, truth)
    voice = vowel(210, "neutral_long", hnr_db=40)
    truth = ltas_truth(210, "neutral_long", -6.0)
    offset = voice.samples + 0.05
    add("Held at 210 Hz, DC offset equal to the voice level", offset, RATE, truth)
    for label, name in CLIPS:
        add(label, *clip(name), {})
    # Overlap-add moves only the pitch and keeps the clip's spectral envelope.
    samples, rate = clip("slt_wav")
    # Overlap-add picks random periods in unvoiced sound; a fixed seed repeats the table.
    run("random_initializeWithSeedUnsafelyButPredictably: 1")
    raised = call(sound_of(samples, rate), "Change gender", 75, 600, 1.0, 280, 1.0, 1.0)
    add("Public clip, WAV, pitch raised to 280 Hz", raised.values[0], rate, {})
    return rows


@cache
def _sibilant_rows() -> dict[str, list[Row]]:
    """Measure each take. The known value is the median over its /s/ sounds, without /sh/."""
    rows: dict[str, list[Row]] = {key: [] for key in (*MOMENTS, "count", "duration")}

    def add(
        case: str, samples: np.ndarray, rate: int, spans: list[tuple[int, int]], truth: list
    ) -> None:
        found = analyze(samples, rate).sibilants
        app = (
            [found.center_of_gravity_hz, found.spread_hz, found.skewness, found.kurtosis]
            if found
            else [None] * 4
        )
        praat, second = praat_moments(samples, rate, spans), direct_moments(samples, rate, spans)
        for key, *values in zip(MOMENTS, truth, app, praat, second, strict=True):
            rows[key].append(Row(case, *values))
        known = bool(truth[0])
        count, seconds = len(spans), sum(b - a for a, b in spans) / rate
        rows["count"].append(
            Row(case, count if known else None, found.segment_count if found else 0, None, count)
        )
        rows["duration"].append(
            Row(
                case,
                seconds if known else None,
                found.total_duration_s if found else 0.0,
                None,
                seconds,
            )
        )

    cases: list[tuple[str, list[Density]]] = [
        ("/s/ centered at 5.5 kHz", [peak_density(5500, 1000)] * 4),
        ("/s/ centered at 7 kHz, narrow", [peak_density(7000, 500)] * 4),
        ("Same /s/ with a flat floor 30 dB down", [peak_density(7000, 500, 1e-3)] * 4),
        ("/s/ centered at 9 kHz", [peak_density(9000, 1000)] * 4),
        ("/s/ centered at 4.2 kHz", [peak_density(4200, 700)] * 4),
        (
            "Three /s/ at 4.2 kHz and one at 5.5 kHz",
            [peak_density(4200, 700)] * 3 + [peak_density(5500, 700)],
        ),
        ("/s/ at 7 kHz, alternating with /sh/", [peak_density(7000, 700), sh_density] * 3),
    ]
    for case, densities in cases:
        samples, spans = utterance(densities)
        wanted = [i for i, density in enumerate(densities) if density is not sh_density]
        truth = np.median([moment_truth(densities[i]) for i in wanted], axis=0).tolist()
        add(case, samples, RATE, [spans[i] for i in wanted], truth)
    for label, name in CLIPS:
        samples, rate = clip(name)
        add(label, samples, rate, clip_spans(samples, rate), [None] * 4)
    return rows


def _ltas_numbers() -> list[Number]:
    rows = _ltas_rows()
    return [
        Number(
            key="alpha_ratio",
            label="Alpha ratio",
            unit="dB",
            definition=(
                "Mean energy per hertz from 1 to 5 kHz over mean energy per hertz from 50 Hz to "
                "1 kHz, over the whole recording."
            ),
            praat_method="To Ltas (100 Hz), then Get slope 50 1000 1000 5000, energy averaging.",
            second_method=(
                "openSMILE eGeMAPSv02, voiced frames only, minus 6.2 dB because it adds up each "
                "band instead of averaging it."
            ),
            ignorable="1 dB. Moving the pitch of a held vowel by a few hertz changes it more.",
            verdict="agrees",
            cause=(
                "The app and Praat match to 0.01 dB. openSMILE matches on steady vowels. On the "
                "clip it differs by 2.4 dB because it averages dB over frames, so quiet frames "
                "count as much as loud ones. Averaging energy over voiced frames only gives "
                "-17.8, close to the app. A DC offset as large as the voice moves the app and "
                "Praat by 2 dB, because half of the 0 to 100 Hz band is counted as 50 to 100 Hz. "
                "Bands of 50 Hz in Praat remove that error."
            ),
            trust=(
                "The app, for a recording without a DC offset or rumble. On a held vowel,"
                " pitch alone moves the true value by 9 dB from 130 to 300 Hz, and by 1 "
                "to 2 dB on a public clip raised by up to 60%. A higher value there does "
                "not mean a brighter or less breathy voice."
            ),
            rows=rows["alpha_ratio"],
        ),
        Number(
            key="hammarberg_index",
            label="Hammarberg index",
            unit="dB",
            definition=(
                "Strongest 100 Hz band below 2 kHz minus the strongest from 2 to 5 kHz, with a "
                "parabola drawn through each peak and its neighbors."
            ),
            praat_method="To Ltas (100 Hz), then Get maximum in each range without interpolation.",
            second_method="openSMILE eGeMAPSv02, the mean over voiced frames.",
            ignorable="2 dB, about the change from one held pitch to the next.",
            verdict="setting",
            cause=(
                "Drawing a parabola through 100 Hz bands moves the value by up to 3.4 dB when "
                "neighboring bands each hold one harmonic. Praat's parabolic setting gives the "
                "same values as the app. Plain bands are off by up to 3 dB too, when a harmonic "
                "falls on the edge between two bands."
            ),
            trust="Either one for speech. The clips differ by less than 0.3 dB.",
            rows=rows["hammarberg_index"],
        ),
        Number(
            key="spectral_slope",
            label="Spectral slope",
            unit="dB per octave",
            definition=(
                "Straight line through the level of each 100 Hz band from 100 Hz to 5 kHz "
                "against the logarithm of frequency."
            ),
            praat_method="To Ltas (100 Hz), then Report spectral tilt 100 5000, logarithmic.",
            second_method=(
                "The same line through Praat's pitch-corrected bands, which hold no gaps between "
                "harmonics."
            ),
            ignorable="0.5 dB per octave. Changing the voice source by 3 moves the value by 3.",
            verdict=("different definition"),
            cause=(
                "The app and Praat draw the same plain line, so this is a property of the"
                " definition and not a coding error. Bands below the lowest harmonic are "
                "empty once the pitch stays above 200 Hz. They pull the left end of the "
                "line down, so the slope looks flatter. Fitting only the bands from the "
                "pitch up gives -8.8 at 210 Hz and -9.3 at 300 Hz, where the app gives "
                "-7.4 and -6.8."
            ),
            trust=(
                "The pitch-corrected line when pitch differs between recordings. Raising "
                "pitch alone flattened the app's slope by about 1.5 in one public clip "
                "and by up to 3.7 on held vowels. The help text does not say so."
            ),
            rows=rows["spectral_slope"],
        ),
    ]


def _sibilant_numbers() -> list[Number]:
    rows = _sibilant_rows()
    praat = "Spectrum of each whole hiss, Filter (pass Hann band) 1000 8000, then {} with power 2."
    direct = "The published moment formula on an averaged 25 ms spectrum from 1 to 8 kHz."
    return [
        Number(
            key="sibilant_cog",
            label="Sibilant center of gravity",
            unit="Hz",
            definition=(
                "Power-weighted mean frequency from 1 to 8 kHz in 25 ms frames. The app takes the "
                "median over each hiss, then over all hisses."
            ),
            praat_method=praat.format("the center of gravity"),
            second_method=direct,
            ignorable="100 Hz, less than one /s/ to the next.",
            verdict="different definition",
            cause=(
                "The formula is right. The app drops every hiss whose center is below 4.5"
                " kHz. An /s/ that low is unusual, but published centers of women's /sh/ "
                "average about 5.2 kHz, so many of them count as /s/ and pull the number "
                "down. A synthetic /sh/ with its peak at 2.5 to 3.5 kHz never passed. "
                "Nothing above 8 kHz is measured, so an /s/ whose center is 8.9 kHz up to"
                " 11 kHz reads 7.5 kHz, and women's /s/ can reach that."
            ),
            trust=(
                "The app for an /s/ between about 4.6 and 6.5 kHz. Outside that the number does "
                "not show the real /s/, and the text does not say so."
            ),
            digits=0,
            rows=rows["cog"],
        ),
        Number(
            key="sibilant_spread",
            label="Sibilant spread",
            unit="Hz",
            definition="Standard deviation of the hiss spectrum from 1 to 8 kHz, median as above.",
            praat_method=praat.format("Get standard deviation"),
            second_method=direct,
            ignorable="50 Hz, the change from one noise sample to the next.",
            verdict="agrees",
            cause="Same formula. The 8 kHz edge narrows any /s/ centered above about 6.5 kHz.",
            trust="The app, within 1 to 8 kHz.",
            digits=0,
            rows=rows["spread"],
        ),
        Number(
            key="sibilant_skewness",
            label="Sibilant skewness",
            unit="",
            definition="Third standardized moment from 1 to 8 kHz, median as above.",
            praat_method=praat.format("Get skewness"),
            second_method=direct,
            ignorable="0.3, the change from one noise sample to the next.",
            verdict="agrees",
            cause=(
                "Same formula. A flat noise floor 30 dB down moves the true value from -0.2 to "
                "-1.8, so background noise counts as much as the hiss."
            ),
            trust="The app matches the known value, which depends on the room and microphone too.",
            digits=2,
            rows=rows["skewness"],
        ),
        Number(
            key="sibilant_kurtosis",
            label="Sibilant kurtosis",
            unit="",
            definition=(
                "Fourth standardized moment from 1 to 8 kHz, median as above. A bell shape gives 3."
            ),
            praat_method=praat.format("Get kurtosis") + " Praat subtracts 3.",
            second_method=direct,
            ignorable="1, or a third of the bell-shape value.",
            verdict="different definition",
            cause=(
                "Praat subtracts 3 and the app does not. The high value on the public clip is "
                "real. About 1.5% of the power, between 1 and 4 kHz, gives 90% of it: measuring "
                "from 4 kHz up lowers 21 to 9. It is not the neighboring vowel, because the "
                "middle of each hiss gives higher values than its edges."
            ),
            trust="Either one, after adding 3 to Praat's. It mostly measures the weak tail.",
            digits=1,
            rows=rows["kurtosis"],
        ),
        Number(
            key="sibilant_segment_count",
            label="Sibilant count",
            unit="",
            definition="Stretches of at least 40 ms that pass the app's hiss tests.",
            praat_method="none",
            second_method="Built-in count, or stretches of 60 ms with most energy above 4 kHz.",
            ignorable="One in ten.",
            verdict="setting",
            cause=(
                "Hisses centered below 4.5 kHz are dropped, however clear they are. A /sh/ above "
                "that limit is counted. "
                "One /sh/ also split in two, and the 9 kHz take gained a near-silent stretch."
            ),
            trust="The known count.",
            digits=0,
            rows=rows["count"],
        ),
        Number(
            key="sibilant_duration",
            label="Sibilant time",
            unit="s",
            definition="First frame start to last frame end, added over all hisses.",
            praat_method="none",
            second_method="Built-in length, or the same stretches as the count.",
            ignorable="0.02 s for each hiss.",
            verdict="setting",
            cause=(
                "A 25 ms frame that only touches the hiss still counts whole, which adds about "
                "0.035 to 0.05 s to each one. Four hisses of 0.05 s read 0.39 s instead of 0.20."
            ),
            trust="The known length.",
            digits=2,
            rows=rows["duration"],
        ),
    ]


def numbers() -> list[Number]:
    """Measure every number of this family again and return the comparison."""
    return [*_ltas_numbers(), *_sibilant_numbers()]


if __name__ == "__main__":
    from report import section

    print("\n".join(section(number) for number in numbers()))
