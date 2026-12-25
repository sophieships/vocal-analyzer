"""Second opinion on the pitch, voicing, jitter and shimmer numbers.

Every synthetic case carries its own contour, so percentiles, spread and voiced share are
known before any tool runs. Two cases are built to stress the app: a take in two registers,
and a take whose pauses hold faint mains hum.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import cache

import librosa
import numpy as np
import opensmile
from app_numbers import CLIPS, analyze, clip, shown, sound_of
from parselmouth.praat import call
from report import Number, Row
from voices import RATE, glide, pulsed_vowel, silence, vowel

from vocal_analyzer.models.results import AnalysisResult

HOP_S = 0.01
Stats = dict[str, float]


@dataclass
class Case:
    """One take. ``contour`` holds the true pitch per sample, with zero where nothing is voiced."""

    name: str
    samples: np.ndarray
    rate: int
    contour: np.ndarray | None = None


def _join(parts: list[tuple[np.ndarray | float, float]]) -> tuple[np.ndarray, np.ndarray]:
    """Join vowels and pauses. A pitch of zero makes a pause of the given length."""
    samples, contour = [], []
    for pitch, seconds in parts:
        if np.isscalar(pitch) and pitch == 0:
            piece = silence(seconds)
            contour.append(np.zeros(len(piece)))
        else:
            voice = vowel(pitch, seconds=seconds, fade_s=0.01)
            piece = voice.samples
            contour.append(voice.truth["f0"])
        samples.append(piece)
    return np.concatenate(samples), np.concatenate(contour)


def _hum(samples: np.ndarray, level_db: float) -> np.ndarray:
    """Add a 120 Hz tone at a level relative to the 0.05 RMS voice, plus faint recorder noise."""
    t = np.arange(len(samples)) / RATE
    tone = 0.05 * 10 ** (level_db / 20) * np.sqrt(2) * np.sin(2 * np.pi * 120 * t)
    return samples + tone + 1e-4 * np.random.default_rng(3).standard_normal(len(samples))


@cache
def _cases() -> tuple[Case, ...]:
    t = np.arange(3 * RATE) / RATE
    rise = glide(90.0, 350.0, 3.0)
    vibrato = 200.0 * 2 ** (np.sin(2 * np.pi * 5.5 * t) / 12)
    fall = np.concatenate([glide(230.0, 190.0, 1.6), glide(190.0, 95.0, 0.4)])
    registers = _join([(0, 0.3), (110.0, 2.4), (0, 0.3), (260.0, 0.6), (0, 0.3)])
    words = _join([(0, 0.1)] + [(200.0, 0.1), (0, 0.1)] * 12)
    paused = _join([(0, 0.4)] + [(200.0, 0.5), (0, 0.75)] * 4)
    steady = np.full(2 * RATE, 200.0)
    breathy = vowel(110.0, "a_low", tilt_db_per_octave=-12.0, hnr_db=10.0)
    real = [Case(f"Public clip {name}", *clip(name)) for name in CLIPS]
    return (
        Case("Steady 200 Hz", vowel(200.0).samples, RATE, steady),
        Case("Breathy 110 Hz, noise 10 dB below", breathy.samples, RATE, breathy.truth["f0"]),
        Case("Glide 90 to 350 Hz", vowel(rise).samples, RATE, rise),
        Case("Vibrato, 1 semitone each way", vowel(vibrato).samples, RATE, vibrato),
        Case("Phrase that falls 230 to 95 Hz", vowel(fall, "a_low").samples, RATE, fall),
        Case("110 Hz for 2.4 s, 260 Hz for 0.6 s", registers[0], RATE, registers[1]),
        Case("0.1 s words, 0.1 s pauses", words[0], RATE, words[1]),
        Case("Pauses, no hum", paused[0], RATE, paused[1]),
        Case("Pauses, 120 Hz hum 40 dB down", _hum(paused[0], -40.0), RATE, paused[1]),
        *real,
    )


def _stats(frames: np.ndarray, step_s: float = HOP_S) -> Stats:
    """Return every pitch statistic from the published formulas. Zero marks unvoiced."""
    voiced = frames[frames > 0]
    if not len(voiced):
        return {"voiced": 0.0, "frames": 0.0}
    p5, p25, p75, p95 = np.percentile(voiced, [5, 25, 75, 95])
    return {
        "median": float(np.median(voiced)),
        "semitones": float(np.std(12 * np.log2(voiced))),
        "p5": float(p5),
        "p95": float(p95),
        "iqr": float(p75 - p25),
        "span": float(p95 - p5),
        "quotient": float(np.std(voiced) / np.mean(voiced)),
        "voiced": 100 * len(voiced) / len(frames),
        "frames": len(voiced) * step_s / HOP_S,
    }


def _app(result: AnalysisResult) -> Stats:
    seen, pitch = shown(result), result.pitch
    values = {
        "median": seen["f0"],
        "semitones": seen["pitch_expressiveness"],
        "p5": pitch.p5_hz,
        "p95": pitch.p95_hz,
        "iqr": pitch.iqr_hz,
        "span": seen["pitch_range"],
        "quotient": seen["pitch_dynamism_quotient"],
        "voiced": 100 * (seen["percentage_voiced"] or 0.0),
        "frames": seen["num_voiced_frames"],
        "jitter": seen["jitter_local"],
        "shimmer": seen["shimmer_local"],
    }
    return {key: float(value) for key, value in values.items() if value is not None}


def _praat(samples: np.ndarray, rate: int) -> Stats:
    sound = sound_of(samples, rate)
    pitch = sound.to_pitch_ac(time_step=HOP_S, pitch_floor=75.0, pitch_ceiling=600.0)
    points = call([sound, pitch], "To PointProcess (cc)")
    out = _stats(pitch.selected_array["frequency"])
    window = (0, 0, 0.0001, 0.02, 1.3)
    out["jitter"] = 100 * call(points, "Get jitter (local)", *window)
    out["shimmer"] = 100 * call([sound, points], "Get shimmer (local)", *window, 1.6)
    return out


def _pyin(samples: np.ndarray, rate: int) -> Stats:
    """Track with librosa at 8 kHz, which keeps the whole table under a minute."""
    low = librosa.resample(samples, orig_sr=rate, target_sr=8000)
    pitch, _, _ = librosa.pyin(
        low,
        fmin=60,
        fmax=700,
        sr=8000,
        frame_length=512,
        hop_length=80,
        resolution=0.1,
    )
    return _stats(np.nan_to_num(pitch))


@cache
def _smile() -> opensmile.Smile:
    return opensmile.Smile(
        feature_set=opensmile.FeatureSet.eGeMAPSv02,
        feature_level=opensmile.FeatureLevel.Functionals,
    )


def _opensmile(samples: np.ndarray, rate: int) -> Stats:
    """Return openSMILE's means over voiced frames, with shimmer turned from dB into percent."""
    row = _smile().process_signal(samples, rate).iloc[0]
    return {
        "jitter": 100 * float(row["jitterLocal_sma3nz_amean"]),
        "shimmer": 100 * (10 ** (float(row["shimmerLocaldB_sma3nz_amean"]) / 20) - 1),
    }


@cache
def _pitch_measured() -> tuple[tuple[str, Stats, Stats, Stats, Stats], ...]:
    """Measure each take once with every tool, since all pitch numbers share the takes."""
    out = []
    for case in _cases():
        truth = {} if case.contour is None else _stats(case.contour, 1 / case.rate)
        app = _app(analyze(case.samples, case.rate))
        praat = _praat(case.samples, case.rate)
        out.append((case.name, truth, app, praat, _pyin(case.samples, case.rate)))
    return tuple(out)


def _contour_jitter(contour: np.ndarray) -> float:
    """Return local jitter of a smooth contour: periods between whole turns of its phase."""
    turns = np.cumsum(contour) / RATE
    marks = np.interp(np.arange(1, int(turns[-1])), turns, np.arange(len(contour)) / RATE)
    periods = np.diff(marks)
    return float(100 * np.mean(np.abs(np.diff(periods))) / np.mean(periods))


@cache
def _cycle_measured() -> tuple[tuple[str, Stats, Stats, Stats, Stats], ...]:
    """Measure jitter and shimmer on pulse trains, noise, vibrato and the clips."""
    takes: list[tuple[str, np.ndarray, int, Stats]] = []
    for pitch, jitter, shimmer in ((100, 0, 0), (200, 0, 0), (100, 1, 0), (100, 0, 5), (200, 0, 5)):
        voice = pulsed_vowel(float(pitch), jitter_percent=jitter, shimmer_percent=shimmer)
        truth = {
            "jitter": float(voice.truth["jitter_percent"]),
            "shimmer": float(voice.truth["shimmer_percent"]),
        }
        name = f"Pulses {pitch} Hz, jitter {truth['jitter']:.1f}, shimmer {truth['shimmer']:.1f}"
        takes.append((name, voice.samples, RATE, truth))
    still = {"jitter": 0.0, "shimmer": 0.0}
    for noise in (20.0, 10.0):
        samples = vowel(100.0, hnr_db=noise).samples
        takes.append((f"Steady 100 Hz, noise {noise:.0f} dB below", samples, RATE, still))
    for case in _cases():
        if case.name.startswith("Vibrato") and case.contour is not None:
            truth = {"jitter": _contour_jitter(case.contour)}
            takes.append((case.name, case.samples, RATE, truth))
        elif case.contour is None:
            takes.append((case.name, case.samples, case.rate, {}))
    return tuple(
        (name, truth, _app(analyze(x, rate)), _praat(x, rate), _opensmile(x, rate))
        for name, x, rate, truth in takes
    )


def _rows(
    measured: Callable[[], tuple[tuple[str, Stats, Stats, Stats, Stats], ...]], key: str
) -> list[Row]:
    return [Row(name, *(tool.get(key) for tool in tools)) for name, *tools in measured()]


_BOUNDS_CAUSE = (
    "A setting. The first pass searches 60 to 700 Hz and finds both registers. The second "
    "then searches only 0.75 times the lower quartile to 1.5 times the upper quartile, here "
    "82.5 to 165 Hz, so it drops the 260 Hz part or reads it as 86.7 Hz, a third of the true "
    "pitch. It takes a register that fills less than about a quarter of the voiced time and "
    "lies outside those limits: 110 with 165 Hz is fine, 110 with 180 Hz is not. A quick fall"
    " at the end of a phrase is cut in the same way, and a slow even fall is not. Keeping the"
    " first pass gives P5 110, P95 260 and 6.0 semitones."
)
_HUM_CAUSE = (
    "The app's only voicing gate is a fixed one near -80 dBFS, not one relative to the "
    "loudest speech. A steady hum in the pauses then counts as voice when it has energy at "
    "100 or 120 Hz, or at 60 Hz with harmonics, and is about 5 dB louder than the room noise."
    " A lone 50 or 60 Hz tone and plain room noise do no harm. P5 and Expressiveness go wrong"
    " first, and the median once pauses rival speech. Dropping frames 30 dB or more below the"
    " loudest one, and changing nothing else, returns the median from 120 to 200 Hz. Praat "
    "makes the same mistake when its silence threshold is lowered from 0.03 to 0.001, and "
    "librosa makes it too. How common such hum is at home was not measured."
)
_BOUNDS_POINTER = "The narrow second search is explained under Expressiveness."
_HUM_POINTER = "Hum in pauses counts as voice, as explained under Median pitch."
_PRAAT = "To Pitch (ac), step 0.01 s, floor 75 Hz, ceiling 600 Hz, other settings standard."
_PYIN = "librosa.pyin at 8 kHz, 60 to 700 Hz, step 0.01 s, then the published formula in numpy."
_KNOWN = "The known contour decides."
_SPLIT = "setting for two registers, mistake for hum"


def _pitch_numbers() -> list[Number]:
    def number(key: str, label: str, unit: str, stat: str, digits: int, **text: str) -> Number:
        return Number(
            key=key,
            label=label,
            unit=unit,
            praat_method=_PRAAT,
            second_method=_PYIN,
            digits=digits,
            rows=_rows(_pitch_measured, stat),
            **text,
        )

    return [
        number(
            "f0",
            "Median pitch",
            "Hz",
            "median",
            1,
            definition="The median pitch over the 10 ms frames in which the app found a pitch.",
            ignorable="2 Hz, about 1% of a speaking pitch.",
            verdict=("mistake when pauses hold hum"),
            cause=_HUM_CAUSE + " Without hum the app is within 2.5 Hz on every take here.",
            trust=_KNOWN + " Trust the app on clean takes and Praat when pauses hold hum.",
        ),
        number(
            "pitch_expressiveness",
            "Expressiveness",
            "semitones",
            "semitones",
            2,
            definition="The standard deviation of pitch in semitones over voiced frames.",
            ignorable="0.3 semitones, small beside ordinary speech at about 2.",
            verdict=_SPLIT,
            cause=_BOUNDS_CAUSE + " " + _HUM_POINTER + " That raises this number.",
            trust=_KNOWN + " Trust Praat at 75 to 600 Hz for takes in two registers.",
        ),
        *(
            number(
                "f0_distribution",
                label,
                "Hz",
                stat,
                1,
                definition=definition,
                ignorable="5 Hz, about what one odd word moves it.",
                verdict=verdict,
                cause=cause,
                trust=_KNOWN + " Trust Praat at 75 to 600 Hz for these takes.",
            )
            for label, stat, definition, verdict, cause in (
                (
                    "Low pitch (P5)",
                    "p5",
                    "The 5th percentile of voiced pitch.",
                    _SPLIT,
                    _BOUNDS_POINTER + " " + _HUM_POINTER,
                ),
                (
                    "High pitch (P95)",
                    "p95",
                    "The 95th percentile of voiced pitch.",
                    "setting",
                    _BOUNDS_POINTER,
                ),
                (
                    "Middle half (IQR)",
                    "iqr",
                    "The 75th minus the 25th percentile of pitch.",
                    "mistake when pauses hold hum",
                    _HUM_POINTER,
                ),
            )
        ),
        number(
            "pitch_range",
            "Pitch range",
            "Hz",
            "span",
            1,
            definition="The 95th minus the 5th percentile of voiced pitch.",
            ignorable="10 Hz, the sum of the slack at both ends.",
            verdict=_SPLIT,
            cause=_BOUNDS_POINTER + " " + _HUM_POINTER,
            trust=_KNOWN + " Trust Praat at 75 to 600 Hz for takes in two registers.",
        ),
        number(
            "pitch_dynamism_quotient",
            "Relative pitch variation",
            "",
            "quotient",
            3,
            definition="The standard deviation of pitch in Hz divided by its mean.",
            ignorable="0.02, small beside ordinary speech at about 0.12.",
            verdict=_SPLIT,
            cause=_BOUNDS_POINTER + " " + _HUM_POINTER,
            trust=_KNOWN + " Trust Praat at 75 to 600 Hz for takes in two registers.",
        ),
        number(
            "percentage_voiced",
            "Voiced share",
            "%",
            "voiced",
            1,
            definition="Frames with a pitch divided by all frames, pauses included.",
            ignorable="5 points.",
            verdict=("mistake when pauses hold hum"),
            cause=_HUM_POINTER + " Separately, each 50 ms frame counts as voiced when only part of "
            "it holds voice, so many short words read high: 0.1 s words in 0.1 s pauses are "
            "48% voiced and the app shows 58.5%. Shortening its frames to 30 ms, and changing "
            "nothing else, gives 48.4%. Praat uses 40 ms frames and shows 53.4%.",
            trust=_KNOWN + " All tools read high on short words, the app most.",
        ),
        number(
            "num_voiced_frames",
            "Voiced frames",
            "frames",
            "frames",
            0,
            definition="The count of 10 ms frames with a pitch, less frames marked as hissing /s/. "
            "The known value is the voiced time divided by 10 ms.",
            ignorable="5%, since it only says how much voice the formants rest on.",
            verdict=("mistake when pauses hold hum"),
            cause=_HUM_POINTER + " A steady take loses the 4 or 5 frames that do not fit at its "
            "edges.",
            trust=_KNOWN,
        ),
    ]


def _cycle_numbers() -> list[Number]:
    second = "openSMILE eGeMAPSv02, mean over voiced frames"
    return [
        Number(
            key="jitter_local",
            label="Jitter",
            unit="%",
            definition="The mean change between neighboring periods divided by the mean period. "
            "Periods come from matching each cycle's waveform with the next.",
            praat_method="To PointProcess (cc), then Get jitter (local) with 0.0001, 0.02, 1.3.",
            second_method=second + ", jitterLocal.",
            ignorable="0.3 points, small beside the 1.5 to 1.8 of a real sentence.",
            verdict="agrees",
            cause="Small gaps come from noise. Vibrato alone gives 0.6% because the pitch really "
            "changes between cycles, and the known value from the contour says the same.",
            trust="Either. The app and Praat stay close to the pulse list.",
            digits=2,
            rows=_rows(_cycle_measured, "jitter"),
        ),
        Number(
            key="shimmer_local",
            label="Shimmer",
            unit="%",
            definition="The mean change between neighboring cycle heights divided by the mean "
            "height. A height is the highest minus the lowest sample of a cycle.",
            praat_method="Get shimmer (local) with 0.0001, 0.02, 1.3, 1.6. Praat uses the level "
            "near each pulse, not the height of the whole cycle.",
            second_method=second + ", shimmerLocaldB as percent.",
            ignorable="1 point, small beside the 6 to 7 of a real sentence.",
            verdict="different definition",
            cause=(
                "Noise lifts the highest and lowest samples, so a perfectly steady 100 Hz"
                " voice with noise 10 dB down reads 4.1 in the app and 2.3 in Praat. "
                "openSMILE stays within about 0.75 points of the app there. Each cycle "
                "also rings into the next, which moves every tool away from the pulse "
                "list. Cycle heights cut at the known pulse times give 4.12 and 8.18 "
                "where the app gives 4.17 and 8.17, so the app measures its own "
                "definition correctly."
            ),
            trust="Either, but never compare a value from the app with one from Praat.",
            digits=2,
            rows=_rows(_cycle_measured, "shimmer"),
        ),
    ]


def numbers() -> list[Number]:
    """Recompute every pitch, voicing, jitter and shimmer comparison."""
    return _pitch_numbers() + _cycle_numbers()
