"""Second opinion on the voice quality numbers: HNR, CPPS and the harmonic differences.

Every value is computed three ways: by the app, by Praat, and by direct numpy code written
from the published formulas. Synthetic vowels carry the true value.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from app_numbers import CLIPS, analyze, clip, shown
from quality_reference import (
    Triple,
    band_hnr,
    coherence,
    direct_cpps,
    fitted_hnr,
    frame_harmonics,
    model_severity,
    moving_pitch,
    praat_cpps,
    praat_hnr,
    true_harmonics,
)
from report import Number, Row
from voices import RATE, Voice, silence, vowel

from vocal_analyzer.models.results import AnalysisResult


@dataclass
class Case:
    """One recording and, for a synthetic voice, the harmonic differences it was built with."""

    name: str
    samples: np.ndarray
    rate: int
    result: AnalysisResult
    app: dict[str, float | None]
    hnr: float | None = None
    harmonics: Triple | None = None
    pitch: float | None = None


def _cases() -> list[Case]:
    def built(name: str, voice: Voice, f0: float, samples: np.ndarray | None = None) -> Case:
        x = voice.samples if samples is None else samples
        result = analyze(x, voice.rate)
        noise = band_hnr(float(voice.truth["hnr_db"]), voice.rate)
        truth = true_harmonics(voice, f0)
        return Case(name, x, voice.rate, result, shown(result), noise, truth, f0)

    def steady(name: str, f0: float, kind: str, hnr: float = 20.0, tilt: float = -6.0) -> Case:
        return built(name, vowel(f0, kind, hnr_db=hnr, tilt_db_per_octave=tilt), f0)

    contour = moving_pitch(120.0, 0.5)
    level = np.full(len(contour), 120.0)
    ah = vowel(200.0, "a_high", hnr_db=20.0)
    half = len(ah.samples) // 2
    # The pause is 30 % of the finished recording.
    gap = silence(len(ah.samples) / RATE * 0.3 / 0.7)
    paused = np.concatenate([ah.samples[:half], gap, ah.samples[half:]])
    cases = [
        steady("/a/, 100 Hz", 100.0, "a_high"),
        built("/a/, 200 Hz", ah, 200.0),
        steady("/a/, 300 Hz", 300.0, "a_high"),
        steady("/a/, 200 Hz, noisy (5 dB)", 200.0, "a_high", hnr=5.0),
        built("/a/, 200 Hz, 30 % pauses", ah, 200.0, paused),
        steady("/i/, 180 Hz", 180.0, "i_high"),
        steady("/u/, 300 Hz", 300.0, "u_low"),
        built("Schwa, 120 Hz, level pitch", vowel(level, hnr_db=30.0), 120.0),
        built("Schwa, 120 Hz, pitch moves 0.5 semitones", vowel(contour, hnr_db=30.0), 120.0),
        built(
            "Schwa, 120 Hz, level pitch, breathier source",
            vowel(level, hnr_db=30.0, tilt_db_per_octave=-8.0),
            120.0,
        ),
    ]
    for key in CLIPS:
        samples, rate = clip(key)
        result = analyze(samples, rate)
        cases.append(Case(f"Clip {key}", samples, rate, result, shown(result)))
    return cases


def _difference_rows(cases: list[Case]) -> tuple[list[Row], list[Row], list[Row], list[Row]]:
    """Return rows for raw H1-H2, H1*-H2*, H1*-A3* and the coherence built on the second."""
    tables: tuple[list[Row], list[Row], list[Row], list[Row]] = ([], [], [], [])
    for case in cases:
        quality = case.result.voice_quality
        praat = frame_harmonics(case.samples, case.rate, praat=True)
        direct = frame_harmonics(case.samples, case.rate, praat=False)
        app = (
            (quality.raw_h1_h2_db, quality.corrected_h1_h2_db, quality.h1_a3_db)
            if quality
            else (None, None, None)
        )
        for i in range(3):
            truth = case.harmonics[i] if case.harmonics else None
            tables[i].append(Row(case.name, truth, app[i], praat[i], direct[i]))
        median = case.result.pitch.median
        truth = coherence(case.pitch, case.harmonics[1]) if case.pitch and case.harmonics else None
        score = case.app["f0_tilt_coherence"]
        by_praat, by_hand = (
            None if median is None or tilt is None else coherence(median, tilt)
            for tilt in (praat[1], app[1])
        )
        tables[3].append(Row(case.name, truth, score, by_praat, by_hand))
    return tables


HARMONIC_PRAAT = (
    "Hanning frames of four periods at each frame's own pitch, To Spectrum, the peak within 0.2 "
    "of the pitch around each harmonic, then the median over up to 60 frames. Formants come from "
    "To Formant (burg), the ceiling is 5000 Hz, or 5500 Hz above 150 Hz."
)
HARMONIC_DIRECT = (
    "The same frames through numpy's FFT, with the correction of Iseli, Shue and Alwan (2007) "
    "written from the paper. Pitch and formants are Praat's, so only the spectrum is independent."
)


def numbers() -> list[Number]:
    """Recompute every voice quality number and return what the comparison found."""
    cases = _cases()
    raw, corrected, h1_a3, match = _difference_rows(cases)
    hnr_rows = [
        Row(
            case.name,
            case.hnr,
            case.app["hnr_db"],
            praat_hnr(case.samples, case.rate),
            fitted_hnr(case.samples, case.rate),
        )
        for case in cases
    ]
    cpps_rows = [
        Row(
            case.name,
            None,
            case.app["cpps_db"],
            praat_cpps(case.samples, case.rate),
            direct_cpps(case.samples, case.rate),
        )
        for case in cases
    ]
    model_rows = [
        Row(
            case.name,
            None,
            case.app["voice_quality_perception"],
            None,
            model_severity(case.result),
        )
        for case in cases
    ]
    return [
        Number(
            key="hnr_db",
            label="HNR (Voice Clarity)",
            unit="dB",
            definition="Mean over voiced frames of the periodic share of the power against the "
            "rest, from the normalized autocorrelation, below 8 kHz.",
            praat_method="To Harmonicity (cc) with 0.01, 75, 0.1, 1.0 on the original file, mean "
            "over frames that are not -200.",
            second_method="Least-squares fit of all harmonics below 8 kHz to three-period frames. "
            "What is left is noise.",
            ignorable="1 dB. Both tools err by almost that on steady 16 kHz vowels.",
            verdict="setting",
            cause=(
                "The known value is the HNR below 8 kHz, because the app first "
                "resamples to 16 kHz. White noise loses 4.4 dB of its power there, "
                "which is the gap to Praat at 44.1 kHz. Room noise falls with "
                "frequency, so the gap shrinks: pink noise leaves 0.6 dB. On 16 kHz "
                "vowels with white noise both are within 0.8 dB of the known value. On "
                "the clips Praat reaches the app's value within 0.1 dB when it gets the"
                " app's pitch floor of 136.5 Hz in place of 75 Hz."
            ),
            trust=(
                "The app, within 1.3 dB of the known value in every row. Noise that "
                "falls 5 dB per octave makes both tools read 2.5 dB high. A pitch that "
                "moves far lowers every tool: 4 semitones once a second at 120 Hz costs"
                " 3.5 dB."
            ),
            rows=hnr_rows,
        ),
        Number(
            key="cpps_db",
            label="CPPS (Vocal Clarity)",
            unit="dB",
            definition="Height of the cepstral peak over a line fitted against the logarithm of "
            "quefrency, which is also subtracted before smoothing. Mean over all frames, with "
            "pauses.",
            praat_method="To PowerCepstrogram 60, 0.002, 5000, 50, then Get CPPS: no, 0.01, 0.001, "
            "60, 330, 0.05, parabolic, 0.001, 0, Straight, Robust.",
            second_method="Numpy: power cepstrum, averages over 10 ms and 1 ms, peak height over "
            "a robust straight line.",
            ignorable="0.5 dB, the change from small choices such as the window's exact samples.",
            verdict="different definition",
            cause="The shape of the line. For /a/ at 200 Hz the standard settings give 14.0 dB. "
            "Changing only the line to exponential decay gives 9.1, changing only the subtraction "
            "gives 13.2, and changing both gives the app's 9.5. The gap grows with pitch: none at "
            "100 Hz, 4.4 dB at 200 Hz.",
            trust=(
                "Neither has a true value. Praat with the app's two settings repeats "
                "the app to 0.01 dB, so the arithmetic is right, and Praat's manual "
                "offers both lines. The app's version falls 9.8 dB from 100 to 300 Hz "
                "with the same source and noise, and the straight line 5.2 dB. On a "
                "public clip raised from 124 to 306 Hz the app falls 3.5 dB and the "
                "straight line 1.3 dB. Do not compare the app's number with published "
                "norms, or across very different pitches."
            ),
            rows=cpps_rows,
        ),
        Number(
            key="voice_quality",
            label="Voice Quality (H1*-A3*)",
            unit="dB",
            definition="First harmonic minus the harmonic nearest F3, with the lift of F1 and F2 "
            "removed from the first and of F1 to F3 from the second. Shown in place of H1*-H2* "
            "whenever F3 is found.",
            praat_method=HARMONIC_PRAAT,
            second_method=HARMONIC_DIRECT,
            ignorable="3 dB, less than one vowel differs from another.",
            verdict="mistake",
            cause=(
                "The app takes one spectrum of the whole recording and reads the peaks "
                "near the median pitch. When pitch moves, harmonic k spreads over k "
                "times as many Hz as the first, so its peak drops. A pitch that moves "
                "by half a semitone at 120 Hz changes the app's value from 8.7 to 22.6 "
                "dB with the same source, tract and noise. Another synthesizer gave a "
                "rise of 12 to 14 dB. Even 0.1 semitone adds 6 dB or more. The rise is "
                "largest for nearly level pitch and shrinks as intonation widens: from "
                "0.5 to 1.5 times its own intonation, a public clip moved by 3 dB, and "
                "at zero it read 27.9 against 16.0 at twice. Recording length alone "
                "changes nothing. Noise also widens the F3 bandwidth estimate, so /a/ "
                "at 200 Hz reads 7.9 dB at an HNR of 30 dB and about 0 at 10 dB."
            ),
            trust=(
                "Neither for small differences. The app can put a nearly level voice "
                "above one whose source is truly breathier. Short frames follow pitch "
                "movement better, but they read too low on breathy vowels: 10.6 where "
                "16.9 is known. In ordinary readings by one speaker, a change under "
                "about 3 dB can come from intonation alone."
            ),
            rows=h1_a3,
        ),
        Number(
            key="raw_h1_h2_db",
            label="Raw H1-H2",
            unit="dB",
            definition="First harmonic minus the second, uncorrected. Also stored as "
            "spectral_tilt.",
            praat_method=HARMONIC_PRAAT,
            second_method="The same frames through numpy's FFT.",
            ignorable="1 dB, a sixteenth of the tilt bands.",
            verdict="mistake",
            cause=(
                "Two separate errors. When pitch moves, the whole-recording spectrum "
                "smears each harmonic, as explained under H1*-A3*. Steady voices are "
                "off too, by up to 1.8 dB here, because the spectrum has few bins and "
                "the true peak falls between two of them. For the steady schwa, padding"
                " the same samples to 8 times the length moves 2.1 dB to the true 3.9 "
                "dB. Padding does not help a moving pitch, and a window adds nothing."
            ),
            trust="Short windowed frames. They stay within 0.5 dB of the known value.",
            rows=raw,
        ),
        Number(
            key="corrected_h1_h2_db",
            label="Corrected H1*-H2*",
            unit="dB",
            definition="First minus second harmonic with the lift of F1 and F2 removed. It feeds "
            "the pitch and tilt match and is shown only when H1*-A3* is missing.",
            praat_method=HARMONIC_PRAAT,
            second_method=HARMONIC_DIRECT,
            ignorable="2 dB, one eighth of the tilt bands.",
            verdict="mistake",
            cause=(
                "The spectrum errors of raw H1-H2 carry over. A second error comes from "
                "the estimated formants: in /i/ and /u/, when one of the first two "
                "harmonics is near F1, a small error in F1 or its bandwidth moves the "
                "result by 8 or 9 dB, in the app and in Praat. With the true formants and"
                " bandwidths the app's formula is within 1.2 dB of the known value."
            ),
            trust=(
                "Short frames on open vowels, within 0.4 dB. No tool that estimates its"
                " own formants on /i/ and /u/ when a harmonic is near F1."
            ),
            rows=corrected,
        ),
        Number(
            key="f0_tilt_coherence",
            label="Pitch and tilt match",
            unit="",
            definition="One minus the distance between two positions: median pitch from 90 to "
            "255 Hz and H1*-H2* from -6 to 10 dB, each held to 0 to 1.",
            praat_method="The formula by hand, from Praat's H1*-H2*.",
            second_method="The formula by hand, from the app's own pitch and H1*-H2*.",
            ignorable="0.1. The word shown changes at 0.3 and 0.7.",
            verdict="agrees",
            cause="The arithmetic repeats exactly. Errors come from H1*-H2*: 1.6 dB moves the "
            "score by 0.1. Moving the pitch by half a semitone turns the schwa from neutral to "
            "divergent.",
            trust="The arithmetic, not the score. It inherits every error of H1*-H2*.",
            digits=2,
            rows=match,
        ),
        Number(
            key="voice_quality_perception",
            label="Voice-quality perception",
            unit="0 to 100",
            definition="Severity from a stored linear model of 38 measurements, held to 0 to 100.",
            praat_method="none",
            second_method="Intercept plus coefficients times measurements, with numpy.",
            ignorable="1 point. The typical held-out error is 14 points.",
            verdict="agrees",
            cause="No gap. This checks the arithmetic only, not whether the model is right.",
            trust="The shown number is the model's output.",
            rows=model_rows,
        ),
    ]
