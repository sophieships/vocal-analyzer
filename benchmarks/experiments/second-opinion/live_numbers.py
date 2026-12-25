"""Second opinion on the numbers shown while practicing and on the recording checks."""

from __future__ import annotations

import numpy as np
from app_numbers import analyze, clip, shown, sound_of
from live_reference import (
    RATE,
    decibels,
    envelope_shift,
    harmonic_envelope_spacing,
    highest_bands,
    live_dispersion,
    live_packets,
    live_pitch,
    passage,
    praat_formants,
    praat_pitch,
    praat_snr,
    pyin_pitch,
    talk,
)
from report import Number, Row
from voices import VOWELS, glide, silence, vowel


def _live_pitch_number() -> Number:
    rows = []
    for f0 in (90.0, 120.0, 180.0, 260.0, 350.0):
        x = vowel(f0, seconds=1.0, rate=RATE).samples
        rows.append(
            Row(
                f"Steady vowel at {f0:.0f} Hz",
                f0,
                float(np.median(live_pitch(live_packets(x, RATE)))),
                float(np.median(praat_pitch(x, RATE))),
                analyze(x, RATE).pitch.median,
            )
        )
    for start, end in ((100.0, 200.0), (220.0, 150.0)):
        contour = glide(start, end, 2.0, RATE)
        x = vowel(contour, rate=RATE).samples
        packets = live_packets(x, RATE)
        middle = min(packets, key=lambda p: abs(p.frame.timestamp_s - 1.0))
        praat = sound_of(x, RATE).to_pitch_ac(pitch_floor=60.0, pitch_ceiling=600.0)
        rows.append(
            Row(
                f"Glide {start:.0f} to {end:.0f} Hz, read at its middle",
                float(contour[round(middle.frame.timestamp_s * RATE)]),
                middle.frame.f0_hz,
                praat.get_value_at_time(middle.frame.timestamp_s),
                None,
            )
        )
    x, rate = clip("slt_wav")
    rows.append(
        Row(
            "Public clip, median",
            None,
            float(np.median(live_pitch(live_packets(x, rate)))),
            float(np.median(praat_pitch(x, rate))),
            analyze(x, rate).pitch.median,
        )
    )
    return Number(
        key="live_pitch",
        label="Live pitch in Practice",
        unit="Hz",
        definition="A probabilistic pitch tracker with a 100 ms look-ahead, one value per 20 ms.",
        praat_method="To Pitch (ac), 60 to 600 Hz, median of the voiced frames.",
        second_method="The app's own saved median, because the two should agree on one take.",
        ignorable="About 1 %, or a sixth of a semitone.",
        verdict="agrees",
        cause=(
            "The number describes the sound 115 ms before the newest sample. Read at its own "
            "timestamp it follows a glide with no offset, so the delay is the look-ahead."
        ),
        trust="Any of them. The largest error on steady vowels was 0.3 Hz.",
        rows=rows,
    )


def _live_resonance_number() -> Number:
    cases: list[tuple[str, str, float, tuple[float, ...] | None]] = [
        ("Neutral tract, 120 Hz", "neutral_long", 120.0, None),
        ("Neutral tract, 150 Hz", "neutral_long", 150.0, None),
        ("Neutral tract, 220 Hz", "neutral_long", 220.0, None),
        (
            "Same at 150 Hz, wider F1 to F5",
            "neutral_long",
            150.0,
            (90.0, 120.0, 170.0, 250.0, 350.0),
        ),
        ("Shorter neutral tract, 120 Hz", "neutral_short", 120.0, None),
        ("Shorter neutral tract, 200 Hz", "neutral_short", 200.0, None),
    ]
    rows = []
    for label, name, f0, widths in cases:
        x = vowel(f0, name, seconds=1.0, rate=RATE, bandwidths=widths).samples
        formants = VOWELS[name][0]
        praat = praat_formants(x, RATE)
        rows.append(
            Row(
                label,
                (formants[2] - formants[0]) / 2,
                live_dispersion(live_packets(x, RATE)),
                float((praat[2] - praat[0]) / 2),
                harmonic_envelope_spacing(x, RATE, f0),
            )
        )
    x, rate = clip("slt_wav")
    praat = praat_formants(x, rate)
    rows.append(
        Row(
            "Public clip",
            None,
            live_dispersion(live_packets(x, rate)),
            float((praat[2] - praat[0]) / 2),
            None,
        )
    )
    return Number(
        key="live_resonance",
        label="Live resonance in Practice",
        unit="Hz",
        definition=(
            "Half the distance from F1 to F3, each the median over the last 300 ms, "
            "from linear prediction poles wider than 80 Hz."
        ),
        praat_method="To Formant (burg), 5 formants to 5000 Hz, medians, then (F3 - F1) / 2.",
        second_method="Peaks of the harmonic levels in one long FFT, placed by a parabola.",
        ignorable="About 5 %.",
        verdict="mistake",
        cause=(
            "The live picker throws out any pole narrower than 80 Hz. On a clear vowel it can drop "
            "a real F1, F2 or F3 and take the next pole in its place, so 1000 Hz can read as 1500. "
            "Published bandwidths of real voices are 50 to 90 Hz, so the limit cuts into them. On "
            "held vowels with such bandwidths, 100 to 300 Hz, the live number was more than 10% "
            "off in about a third to 60% of cases, and Praat in about 10%. Lowering only that "
            "limit to 40 Hz repairs the 150 Hz row and makes the shorter tract worse, so it is "
            "no safe fix. The design notes on live feedback already describe this cause."
        ),
        trust="Praat here. The known spacing is 1000 Hz.",
        digits=0,
        rows=rows,
    )


def _resonance_scale_number() -> Number:
    base = passage()
    base_scale = analyze(base, RATE).resonance_scale
    base_formants = praat_formants(base, RATE)

    def row(label: str, truth: float, samples: np.ndarray) -> Row:
        scale = analyze(samples, RATE).resonance_scale
        ratio = scale.scale / base_scale.scale if scale and base_scale else None
        # Praat needs a ceiling that suits the tract, as its manual advises.
        formants = praat_formants(samples, RATE, 5000.0 * truth)
        praat = float(np.exp(np.mean(np.log(formants / base_formants))))
        return Row(label, truth, ratio, praat, envelope_shift(samples, base))

    rows = [
        row(f"All formants times {k}", k, passage(factor=k)) for k in (0.85, 0.9, 1.1, 1.15, 1.25)
    ]
    rows += [
        row("Same tract, pitch 120 instead of 180 Hz", 1.0, passage(f0=120.0)),
        row("Same tract, pitch 300 instead of 180 Hz", 1.0, passage(f0=300.0)),
        row("Same tract, tilt -12 instead of -6 dB", 1.0, passage(tilt=-12.0)),
        row("Same tract, noise 20 dB below the voice", 1.0, passage(snr_db=20.0)),
    ]
    return Number(
        key="resonance_scale",
        label="Resonance scale, relative to the unscaled passage",
        unit="ratio",
        definition=(
            "The shift in log frequency that best fits the harmonic levels to templates of 40 "
            "speakers. The app shows the ratio to their average. Here it is divided by the "
            "app's reading of the unscaled passage, because only that ratio is known."
        ),
        praat_method=(
            "Mean change of the median F1 to F4 from To Formant (burg), ceiling scaled with the "
            "tract."
        ),
        second_method="The slide in log frequency that best lines up two long-term spectra.",
        ignorable="About 0.02.",
        verdict="agrees",
        cause=(
            "The reading stays within 0.02 of the true factor. Pitch from 90 to 350 Hz and tilt "
            "from -12 to 0 dB per octave moved it by less than 1 %."
        ),
        trust="The app for changes in one speaker. The absolute 1.00 cannot be checked this way.",
        digits=3,
        rows=rows,
    )


def _snr_number() -> Number:
    rows = []
    for truth in (10.0, 20.0, 30.0, 40.0):
        x, mask = talk(0.3, truth, consonants=True)
        noise = x[-round(0.2 * RATE) :]
        direct = decibels(float(np.mean(x[mask] ** 2) / np.mean(noise**2)))
        app = analyze(x, RATE).audio_info.estimated_snr_db
        praat = praat_snr(x, RATE)
        rows.append(Row(f"Speech with pauses, {truth:.0f} dB", truth, app, praat, direct))
    for label, pause, truth, consonants in (
        ("Vowels without pauses, noise at 10 dB", 0.0, 10.0, False),
        ("Vowels and /s/ without pauses, noise at 40 dB", 0.0, 40.0, True),
    ):
        x, mask = talk(pause, truth, consonants=consonants)
        app = analyze(x, RATE).audio_info.estimated_snr_db
        rows.append(Row(label, truth, app, praat_snr(x, RATE), None))
    x, _ = talk(0.3, None, consonants=True)
    app = analyze(x, RATE).audio_info.estimated_snr_db
    rows.append(Row("Speech and /s/, pauses of exact zeros", 80.0, app, praat_snr(x, RATE), 80.0))
    x, mask = talk(0.3, 20.0, consonants=True, rate=44_100)
    noise = x[-round(0.2 * 44_100) :]
    app = analyze(x, 44_100).audio_info.estimated_snr_db
    direct = decibels(float(np.mean(x[mask] ** 2) / np.mean(noise**2)))
    rows.append(Row("Speech at 44.1 kHz, 20 dB", 20.0, app, praat_snr(x, 44_100), direct))
    x, rate = clip("slt_wav")
    app = analyze(x, rate).audio_info.estimated_snr_db
    rows.append(Row("Public clip", None, app, praat_snr(x, rate), None))
    return Number(
        key="estimated_snr_db",
        label="Signal-to-noise ratio in the noise warning",
        unit="dB",
        definition=(
            "Mean power of the voiced 25 ms frames over the 10th percentile of the other frames, "
            "after resampling to 16 kHz. The warning appears under 30 dB."
        ),
        praat_method="The same ratio from To Intensity (100 Hz) and To Pitch (ac).",
        second_method="Known voiced samples over a known noise-only stretch, computed in numpy.",
        ignorable="About 3 dB, except near the 30 dB limit.",
        verdict="mistake on takes without quiet pauses",
        cause=(
            "Frames that are not voiced stand for the noise. With no pauses, or with pauses of "
            "exact zeros at 16 kHz, which are left out, only /s/ remains, so clean speech reads "
            "about 11 to 14 dB and is called noisy. The public clip reads 38 dB, and 29 to 19 dB "
            "once its quiet stretches are cut out. Noise at -90 dBFS in the pauses, or zeros "
            "recorded at 22 kHz or more, give over 60 dB. A take with no unvoiced frames gets no "
            "value and no warning even at 10 dB. At 44.1 kHz the reading is about 4 dB high "
            "because noise above 8 kHz is removed first."
        ),
        trust="The app when the take has real pauses. The known value otherwise.",
        rows=rows,
    )


def _bandwidth_number() -> Number:
    rows = []
    for name, hnr in (("a_low", None), ("a_low", 40.0), ("a_low", 30.0), ("a_low", 25.0)):
        x = vowel(150.0, name, hnr_db=hnr, seconds=3.0, rate=RATE).samples
        label = "no noise" if hnr is None else f"white noise at {hnr:.0f} dB"
        rows.append(_bandwidth_row(f"Steady vowel, {label}", 8000.0, x, RATE))
    x = vowel(150.0, "i_low", hnr_db=20.0, seconds=3.0, rate=RATE).samples
    rows.append(_bandwidth_row("Steady /i/, white noise at 20 dB", 8000.0, x, RATE))
    spectrum = np.fft.rfft(vowel(150.0, "a_low", seconds=3.0, rate=RATE, fade_s=0.02).samples)
    spectrum[np.fft.rfftfreq(3 * RATE, 1 / RATE) > 3500.0] = 0
    x = np.fft.irfft(spectrum) + 1e-6 * np.random.default_rng(2).standard_normal(3 * RATE)
    rows.append(_bandwidth_row("Steady vowel cut at 3500 Hz", 3500.0, x, RATE))
    x, rate = clip("slt_wav")
    rows.append(_bandwidth_row("Public clip", None, x, rate))
    return Number(
        key="effective_bandwidth_hz",
        label="Highest frequency the recording holds",
        unit="Hz",
        definition=(
            "The edge where the long-term spectrum falls to a floor, or 8000 Hz. It is not shown "
            "as a number. At 4000 Hz or less it shows a warning and lowers trust in resonance."
        ),
        praat_method="Highest 100 Hz band of To Ltas within 80 dB of the strongest one.",
        second_method="Highest 100 Hz band of a numpy spectrum within 80 dB of the strongest one.",
        ignorable="None across 4000 Hz, where the warning starts.",
        verdict="mistake on some vowels in white noise",
        cause=(
            "A smooth floor above 5600 Hz is taken for a telephone channel. White noise 20 to 30 "
            "dB under a vowel can be such a floor. Only the noise level changed between the rows. "
            "Some vowels never fail, pink noise almost never does, and neither phrases with /s/ "
            "nor the public clip with added noise failed."
        ),
        trust="The known value. These vowels and their noise reach 8000 Hz.",
        digits=0,
        rows=rows,
    )


def _bandwidth_row(label: str, truth: float | None, x: np.ndarray, rate: int) -> Row:
    app = analyze(x, rate).audio_info.effective_bandwidth_hz
    return Row(label, truth, app, *highest_bands(x, rate))


def _time_in_band_number() -> Number:
    half = RATE // 4
    cases: list[tuple[str, list[np.ndarray], float, float]] = [
        ("Glide 150 to 300 Hz, band 165 to 255", [glide(150.0, 300.0, 4.0, RATE)], 165.0, 255.0),
        (
            "Rise and fall 140 to 260 Hz, band 180 to 220",
            [np.concatenate([glide(140.0, 260.0, 2.0, RATE), glide(260.0, 140.0, 2.0, RATE)])],
            180.0,
            220.0,
        ),
        (
            "One second at 200 Hz, three at 150 Hz",
            [np.full(RATE, f) for f in (200.0, 150.0, 150.0, 150.0)],
            165.0,
            255.0,
        ),
        (
            "Twelve 0.25 s words, half in the band",
            [np.full(half, 200.0 if i % 2 else 150.0) for i in range(12)],
            165.0,
            255.0,
        ),
        (
            "Twelve 0.25 s words, each rising 140 to 240 Hz",
            [glide(140.0, 240.0, 0.25, RATE) for _ in range(12)],
            165.0,
            255.0,
        ),
        (
            "Vibrato of 20 Hz around 200 Hz, band 190 to 210",
            [200 + 20 * np.sin(2 * np.pi * 5 * np.arange(4 * RATE) / RATE)],
            190.0,
            210.0,
        ),
    ]
    rows = []
    for label, contours, low, high in cases:
        parts = [silence(0.3, RATE)]
        for contour in contours:
            parts += [vowel(contour, "a_low", fade_s=0.01, rate=RATE).samples, silence(0.3, RATE)]
        x = np.concatenate(parts)

        def share(track: np.ndarray, low: float = low, high: float = high) -> float:
            return float(100 * np.mean((track >= low) & (track <= high)))

        rows.append(
            Row(
                label,
                share(np.concatenate(contours)),
                share(live_pitch(live_packets(x, RATE))),
                share(praat_pitch(x, RATE)),
                share(pyin_pitch(x, RATE)),
            )
        )
    return Number(
        key="percent_in_target",
        label="Time in band in Practice's recap and Progress",
        unit="% of voiced time",
        definition=(
            "The share of live pitch values inside the band, edges included. Ambiguous values and "
            "the first voiced packet after each gap are left out."
        ),
        praat_method="The same share of voiced To Pitch (ac) frames.",
        second_method="The same share of voiced frames from librosa.pyin.",
        ignorable="About 5 points.",
        verdict="agrees",
        cause=(
            "Long sounds agree within 1 point. In 0.25 s words the app is up to 6 points off, "
            "because it drops the first packet of every word; without that rule 75 % reads 69 %. "
            "Fast vibrato reads about 7 points high, probably because the pitch window flattens it."
        ),
        trust="The app, within about 1 point on long sounds and 6 points on short words.",
        rows=rows,
    )


def _duration_number() -> Number:
    rows = []
    for seconds, rate in ((1.0, RATE), (2.5, 44_100), (3.0, 48_000)):
        x = vowel(180.0, rate=rate, seconds=seconds).samples
        rows.append(_duration_row(f"{seconds:.1f} s at {rate / 1000:.1f} kHz", seconds, x, rate))
    x, rate = clip("slt_wav")
    rows.append(_duration_row("Public clip", None, x, rate))
    return Number(
        key="duration_seconds",
        label="Duration",
        unit="s",
        definition="Samples divided by the sample rate, before resampling.",
        praat_method="Get total duration.",
        second_method="Sample count over rate in numpy.",
        ignorable="0.1 s.",
        verdict="agrees",
        cause="No gap.",
        trust="Any of them.",
        digits=2,
        rows=rows,
    )


def _duration_row(label: str, truth: float | None, x: np.ndarray, rate: int) -> Row:
    result = analyze(x, rate)
    return Row(
        label,
        truth,
        shown(result).get("duration_seconds"),
        sound_of(x, rate).duration,
        len(x) / rate,
    )


def numbers() -> list[Number]:
    """Recompute every number of this family."""
    return [
        _live_pitch_number(),
        _live_resonance_number(),
        _resonance_scale_number(),
        _snr_number(),
        _bandwidth_number(),
        _time_in_band_number(),
        _duration_number(),
    ]
