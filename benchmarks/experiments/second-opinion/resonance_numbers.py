"""Second opinions on the resonance numbers: formants, dispersion and tract length.

Every synthetic vowel has formants known by construction, so the known value decides
which tool to trust. Praat runs with fixed ceilings because the app searches for its own.
"""

from __future__ import annotations

from dataclasses import dataclass

import app_numbers
import numpy as np
import parselmouth
import voices
from report import Number, Row
from scipy.linalg import solve_toeplitz
from scipy.signal import resample_poly

from vocal_analyzer.engine.analyzer import AnalysisConfig, prepare_analysis_workspace
from vocal_analyzer.engine.formants import extract_formants
from vocal_analyzer.engine.timeline import extract_timeline_from_workspace
from vocal_analyzer.summaries.timeline_resonance import f1_f3_resonance

# Speed of sound in warm, moist air, as used for vocal tracts by Fitch (1997).
SOUND_CM_S = 35_000.0
FormantSet = tuple[float, ...]


def slope(formants: FormantSet) -> float:
    """Return the straight-line slope of formant against number, with a free intercept."""
    return float(np.polyfit(np.arange(1, len(formants) + 1), formants, 1)[0])


def fitch(formants: FormantSet) -> float:
    """Return the mean gap between neighbors (Fitch 1997), which is (Fn - F1) / (n - 1)."""
    return float(np.mean(np.diff(formants)))


def reby_mccomb(formants: FormantSet) -> float:
    """Return the slope of F_i on (2i - 1) / 2 through the origin (Reby and McComb 2003)."""
    x = (2 * np.arange(1, len(formants) + 1) - 1) / 2
    return float(x @ np.asarray(formants) / (x @ x))


def tract_cm(spacing: float) -> float:
    """Return the length of a uniform tube, closed at one end, with this formant spacing."""
    return SOUND_CM_S / (2 * spacing)


def praat_formants(samples: np.ndarray, rate: int, ceiling: float) -> FormantSet:
    """Return Praat's median F1-F4 over the frames that Praat's pitch calls voiced."""
    sound = parselmouth.Sound(samples, sampling_frequency=rate)
    pitch = sound.to_pitch_ac(pitch_floor=65, pitch_ceiling=600)
    times = pitch.xs()[pitch.selected_array["frequency"] > 0]
    track = sound.to_formant_burg(0.01, 5, ceiling, 0.025, 50)
    return tuple(
        float(np.nanmedian([track.get_value_at_time(i, t) for t in times])) for i in (1, 2, 3, 4)
    )


def lpc_formants(samples: np.ndarray, rate: int) -> FormantSet:
    """Return median F1-F4 from autocorrelation LPC, written from the textbook equations.

    The signal is resampled to 10 kHz. Each 40 ms Hamming frame gives 10 predictor
    coefficients from the normal equations, and complex roots narrower than 700 Hz are
    formants. Frames 20 dB below the loudest one are skipped, in place of a pitch tracker.
    """
    target = 10_000
    common = int(np.gcd(rate, target))
    x = resample_poly(samples, target // common, rate // common)
    x = np.append(x[0], x[1:] - np.exp(-2 * np.pi * 50 / target) * x[:-1])
    size, order = 400, 10
    frames = np.lib.stride_tricks.sliding_window_view(x, size)[::200] * np.hamming(size)
    power = (frames**2).sum(axis=1)
    rows = []
    for frame in frames[power > power.max() / 100]:
        r = np.correlate(frame, frame, "full")[size - 1 : size + order]
        r[0] *= 1 + 1e-9
        roots = np.roots(np.append(1.0, -solve_toeplitz(r[:-1], r[1:])))
        roots = roots[roots.imag > 0]
        freqs = np.angle(roots) * target / (2 * np.pi)
        widths = -np.log(np.abs(roots)) * target / np.pi
        found = np.sort(freqs[(freqs > 90) & (widths < 700)])[:4]
        rows.append(np.append(found, [np.nan] * (4 - len(found))))
    return tuple(float(v) for v in np.nanmedian(np.array(rows), axis=0))


def phrase(pitch: float, scale: float) -> np.ndarray:
    """Return eight short falling vowels spoken with one tract, scaled by ``scale``."""
    parts = [voices.silence(0.1)]
    names = ("a_low", "i_low", "u_low", "neutral_long") * 2
    for name in names:
        formants = tuple(f * scale for f in voices.VOWELS[name][0])
        contour = voices.glide(pitch * 1.12, pitch * 0.9, 0.22)
        part = voices.vowel(contour, name, formants=formants, fade_s=0.015)
        parts += [part.samples, voices.silence(0.05)]
    x = np.concatenate(parts)
    return x + np.random.default_rng(1).standard_normal(len(x)) * 0.05 * 10 ** (-40 / 20)


@dataclass
class Case:
    """One recording with every reading of its formants."""

    name: str
    truth: FormantSet | None
    app: dict[str, float | None]
    praat: dict[float, FormantSet]
    lpc: FormantSet


def measure(name: str, samples: np.ndarray, rate: int, truth: FormantSet | None) -> Case:
    """Run the app's own extraction and both second opinions on one recording."""
    workspace = prepare_analysis_workspace(
        app_numbers.sound_of(samples, rate), config=AnalysisConfig()
    )
    result = extract_formants(
        workspace.sound, workspace.voiced_info, analysis=workspace.formant_analysis
    )
    whole, vowels = result.whole_recording, result.per_vowel
    if whole is None:
        raise ValueError(f"the app gave no formants for {name}")
    row = f1_f3_resonance(extract_timeline_from_workspace(workspace).to_dict())
    average = vowels.aggregate if vowels else None
    evidence = vowels.evidence if vowels else None
    app = {
        "f1_median": whole.f1_median,
        "f2_median": whole.f2_median,
        "f3_median": whole.f3_median,
        "f4_median": whole.f4_median,
        "formant_dispersion": whole.formant_dispersion_hz,
        "vtl_cm": whole.vtl_cm,
        "formant_ceiling_hz": whole.formant_ceiling_hz,
        "resonance_f1_f3": row.summary.value_hz,
        "vowel_f1": average.f1_median if average else None,
        "vowel_f2": average.f2_median if average else None,
        "vowel_f3": average.f3_median if average else None,
        "per_vowel_coverage": float(evidence.segment_count) if evidence else 0.0,
    }
    ceilings = {c: praat_formants(samples, rate, c) for c in (5000.0, 5500.0)}
    return Case(name, truth, app, ceilings, lpc_formants(samples, rate))


def cases() -> list[Case]:
    """Return the shared recordings: good vowels, hard vowels, and the public clips."""
    out = []
    plan = [
        ("neutral vowel, 120 Hz", "neutral_long", 120.0, 1.0),
        ("neutral vowel, 300 Hz", "neutral_long", 300.0, 1.0),
        ("neutral, tract 15% shorter, 120 Hz", "neutral_long", 120.0, 1.15),
        ("ah, 120 Hz", "a_low", 120.0, 1.0),
        ("ee, 120 Hz", "i_low", 120.0, 1.0),
        ("ee, 350 Hz", "i_low", 350.0, 1.0),
        ("oo, 120 Hz", "u_low", 120.0, 1.0),
        ("oo, tract 5% longer, 120 Hz", "u_low", 120.0, 0.95),
        ("bright ee, 220 Hz", "i_high", 220.0, 1.0),
    ]
    for name, vowel, pitch, scale in plan:
        formants = tuple(f * scale for f in voices.VOWELS[vowel][0])
        voice = voices.vowel(pitch, vowel, seconds=1.05, hnr_db=30, formants=formants)
        out.append(measure(name, voice.samples, voice.rate, formants[:4]))
    for clip in ("slt_wav", "slt_mp3_stereo"):
        out.append(measure(f"public clip {clip}", *app_numbers.clip(clip), None))
    return out


def phrase_cases() -> list[Case]:
    """Return one spoken-like phrase where only pitch or only the tract changes."""
    return [
        measure(f"phrase, {pitch:.0f} Hz, tract x{scale}", phrase(pitch, scale), voices.RATE, None)
        for pitch, scale in ((110.0, 1.0), (200.0, 1.0), (300.0, 1.0), (110.0, 1.1), (260.0, 1.1))
    ]


PRAAT = "To Formant (burg) with 5 formants under a fixed {} Hz ceiling, 0.025 s window, "
PRAAT_MEDIAN = "median over frames that Praat's pitch calls voiced."
LPC = "Autocorrelation LPC of order 10 at 10 kHz, solved in numpy from the textbook equations"
SEARCH_CAUSE = (
    "The app searches nine ceilings and can keep a wrong one. On a held, low-voiced 'oo' with"
    " noise 20 to 30 dB down, ceilings 4500 and 5000 found all formants, while 5500 to 6500 "
    "merged F1 with F2, and the search's agreement cost sided with that majority. Removing "
    "that cost picked 4500 again. The error comes and goes with length, pitch and noise: it "
    "needs about 30 dB of noise or more, was rarer in 2 s vowels, and never appeared inside "
    "23 phrases."
)
SEARCH_POINTER = "The search can also keep a wrong ceiling, as explained under F1."
PHRASE_CAUSE = (
    "The phrases here are short separated vowels. In 36 such phrases with the tract "
    "unchanged, going from 110 to 300 Hz lowered Resonance every time, by about 70 Hz on "
    "average. Holding the ceiling at its 110 Hz choice removes about a third of that. With "
    "smooth transitions between vowels the drop is only about 20 Hz, a true 10% change in "
    "tract length was never read backward, and two public recordings raised by up to 60% "
    "showed no clear shift. "
)
VOWEL_CAUSE = (
    "On the clip, F3 is low because the average weights each segment by stability and length. "
    "The two longest vowels have stability 0 and drop out; a plain median of the nine segments "
    "is 3067 Hz, close to the whole recording. "
)
VOWEL_POINTER = "The segment weights are explained under F3 over detected vowels. "


def formant_number(index: int, items: list[Case]) -> Number:
    """Return the comparison of one whole-recording formant median."""
    rows = [
        Row(
            c.name,
            c.truth[index] if c.truth else None,
            c.app[f"f{index + 1}_median"],
            c.praat[5000.0][index],
            c.lpc[index],
        )
        for c in items
    ]
    return Number(
        key=f"f{index + 1}_median",
        label=f"F{index + 1}",
        unit="Hz",
        definition=f"The median of formant {index + 1} over voiced frames, from Burg LPC.",
        praat_method=PRAAT.format(5000) + PRAAT_MEDIAN,
        second_method=LPC + ", median over loud frames.",
        ignorable="About 5%, near the smallest formant change listeners hear.",
        verdict="mistake on some held or separated vowels; close on connected ones",
        cause=SEARCH_POINTER if index else SEARCH_CAUSE,
        trust="The app on most vowels; Praat at 5000 Hz on a low-voiced 'oo'.",
        digits=0,
        rows=rows,
    )


def spacing_numbers(items: list[Case], spoken: list[Case]) -> list[Number]:
    """Return dispersion, tract length and the F1-F3 spacing."""
    dispersion, length, short = [], [], []
    for c in items + spoken:
        known = slope(c.truth) if c.truth else None
        praat = slope(c.praat[5500.0 if c in spoken else 5000.0])
        # On known vowels the second opinion is the other published definition itself.
        second = reby_mccomb(c.truth) if c.truth else slope(c.lpc)
        app = c.app
        dispersion.append(Row(c.name, known, app["formant_dispersion"], praat, second))
        length.append(
            Row(
                c.name,
                tract_cm(known) if known else None,
                app["vtl_cm"],
                tract_cm(praat),
                tract_cm(second),
            )
        )
        f1, _, f3, _ = c.praat[5000.0]
        short.append(
            Row(
                c.name,
                (c.truth[2] - c.truth[0]) / 2 if c.truth else None,
                app["resonance_f1_f3"],
                (f3 - f1) / 2,
                (c.lpc[2] - c.lpc[0]) / 2,
            )
        )
    a, i = voices.VOWELS["a_low"][0][:4], voices.VOWELS["i_low"][0][:4]
    definitions = (
        f"For a known 'ah' the app's slope is {slope(a):.0f} Hz, Fitch's {fitch(a):.0f} and "
        f"Reby and McComb's {reby_mccomb(a):.0f}; for 'ee' {slope(i):.0f}, {fitch(i):.0f} and "
        f"{reby_mccomb(i):.0f}."
    )
    phrase_praat = "Phrases use a 5500 Hz ceiling and other rows 5000 Hz. "
    second_method = (
        "Known vowels: Reby and McComb's slope through the origin, from the true formants. "
        "Phrases and clips: the app's slope on our own LPC formants."
    )
    return [
        Number(
            key="formant_dispersion",
            label="Resonance",
            unit="Hz",
            definition=(
                "The straight-line slope of the F1-F4 medians against formant number, with a "
                "free intercept. It is neither Fitch's mean gap nor Reby and McComb's slope "
                "through the origin."
            ),
            praat_method=PRAAT.format("5000 or 5500") + PRAAT_MEDIAN + " " + phrase_praat,
            second_method=second_method,
            ignorable="About 50 Hz, half of what a 10% change in tract length does.",
            verdict=("mistake on some held or separated vowels; close on connected ones"),
            cause=PHRASE_CAUSE + SEARCH_POINTER + " " + definitions,
            trust=(
                "The known value. On connected speech the app was closer to it than a "
                "fixed 5500 Hz ceiling, with a median error of 17 against 62 Hz."
            ),
            digits=0,
            rows=dispersion,
        ),
        Number(
            key="vtl_cm",
            label="Apparent tract length",
            unit="cm",
            definition="35,000 cm/s divided by twice the Resonance value in Hz.",
            praat_method="The same conversion applied to the Praat spacing above.",
            second_method=second_method,
            ignorable="About 0.8 cm, or 5%.",
            verdict=("mistake on some held or separated vowels; close on connected ones"),
            cause="The conversion is exact. Every error comes from Resonance in Hz.",
            trust="The known value; the app when Resonance is right.",
            digits=1,
            rows=length,
        ),
        Number(
            key="resonance_f1_f3",
            label="Resonance (F1-F3)",
            unit="Hz",
            definition="The median over timeline rows of (F3 - F1) / 2.",
            praat_method=PRAAT.format(5000) + "(F3 - F1) / 2 of the medians.",
            second_method=LPC + ", then (F3 - F1) / 2 of the medians.",
            ignorable="About 50 Hz, half of what a 10% change in tract length does.",
            verdict=("mistake on some held or separated vowels; close on connected ones"),
            cause="This number uses the ceiling the search chose. " + SEARCH_POINTER,
            trust="The app on most vowels; Praat at 5000 Hz on a low-voiced 'oo'.",
            digits=0,
            rows=short,
        ),
    ]


def vowel_numbers(items: list[Case]) -> list[Number]:
    """Return the per-vowel aggregates, the segment count and the chosen ceiling."""
    out = []
    for index in range(3):
        rows = [
            Row(
                c.name,
                c.truth[index] if c.truth else None,
                c.app[f"vowel_f{index + 1}"],
                c.praat[5000.0][index],
                c.lpc[index],
            )
            for c in items
        ]
        out.append(
            Number(
                key=f"per_vowel_f{index + 1}",
                label=f"F{index + 1} over detected vowels",
                unit="Hz",
                definition="The stability-weighted average over the vowel segments found.",
                praat_method=PRAAT.format(5000) + PRAAT_MEDIAN,
                second_method=LPC + ", median over loud frames.",
                ignorable="About 5%, near the smallest formant change listeners hear.",
                verdict="mistake on some held or separated vowels; close on connected ones",
                cause=(VOWEL_CAUSE if index == 2 else VOWEL_POINTER) + SEARCH_POINTER,
                trust="The app on most vowels; Praat at 5000 Hz on a low-voiced 'oo'.",
                digits=0,
                rows=rows,
            )
        )
    counted = [
        Row(c.name, 1.0 if c.truth else None, c.app["per_vowel_coverage"], None, None)
        for c in items
    ]
    ceilings = [Row(c.name, None, c.app["formant_ceiling_hz"], 5000.0, None) for c in items]
    out.append(
        Number(
            key="per_vowel_coverage",
            label="Vowel segments found",
            unit="",
            definition="How many vowel segments the per-vowel formants rest on.",
            praat_method="none",
            second_method="none; a single held vowel should give one segment.",
            ignorable="None on a held vowel.",
            verdict="agrees",
            cause="No gap on held vowels. Real speech has no known count here.",
            trust="The app on held vowels. Its accuracy on speech was not checked.",
            digits=0,
            rows=counted,
        )
    )
    out.append(
        Number(
            key="formant_ceiling_hz",
            label="Formant ceiling",
            unit="Hz",
            definition="The upper frequency limit chosen by the app's search. It is a setting.",
            praat_method="Praat has no search; the column shows the fixed ceiling used here.",
            second_method="none",
            ignorable="Any change that leaves Resonance within 50 Hz.",
            verdict="setting",
            cause="The choice jumps between similar recordings, and Resonance moves with it.",
            trust="Neither: no true ceiling exists.",
            digits=0,
            rows=ceilings,
        )
    )
    return out


def numbers() -> list[Number]:
    """Recompute every resonance number and return one comparison for each."""
    items, spoken = cases(), phrase_cases()
    formants = [formant_number(index, items) for index in range(4)]
    return [*formants, *spacing_numbers(items, spoken), *vowel_numbers(items)]
