"""Lazy optional rendering of measurement sketches."""

import wave
from dataclasses import replace
from io import BytesIO
from typing import cast

import numpy as np
import parselmouth

from vocal_analyzer.engine.voice_quality_perturbation import extract_ltas_measures

from .sketch import SketchParams, SketchUnavailable


class SynthesisUnavailable(RuntimeError):  # noqa: N818
    """The optional renderer is unavailable."""


def render_sketch(params: SketchParams, *, seed: int = 0) -> bytes:
    """Render seeded PCM16 with 40 ms ramps and mild pitch declination.

    Vowel blending needs the neutral tube frame: using vowel F3 in the profile
    would change the tract-scale blend a second time.
    """
    try:
        import klattwerk
    except ImportError as exc:
        raise SynthesisUnavailable(
            "klattwerk is unavailable: run make sync with private repository access"
        ) from exc

    formants = params.formants_hz
    if params.vowel is not None:
        dispersion = formants[3] / 3.5
        formants = klattwerk.tube_profile(dispersion, params.f0_hz).formants
    profile = klattwerk.VoiceProfile(
        name="sketch", f0=params.f0_hz, formants=formants,
        bandwidths=params.bandwidths_hz, oq=params.oq, tl=params.tilt_db, ah=params.ah_db,
        flutter=0.0, jitter=0.0, shimmer=0.0,
    )
    duration = params.duration_s
    if params.vowel is not None:
        track = klattwerk.vowel_track(profile, params.vowel, duration, ramp=0.04)
    else:
        track = profile.track(duration)
        track.set("f0", [
            (0.0, profile.f0 * 0.99), (duration * 0.1, profile.f0 * 1.025),
            (duration, profile.f0 * 0.975),
        ])
        ramp = min(0.04, 0.2 * duration)
        for name, level in (("av", profile.av), ("ah", profile.ah)):
            track.set(name, [
                (0.0, 0.0), (ramp, level), (duration - ramp, level), (duration, 0.0),
            ])
    config = klattwerk.SynthConfig()
    samples = klattwerk.synthesize(track, config, seed=seed)
    return cast(bytes, klattwerk.render_wav_bytes(samples, config.sample_rate))


def match_tilt(params: SketchParams, *, seed: int = 0) -> SketchParams:
    """Match measured LTAS slope relative to this sketch's untilted baseline."""
    if params.measured_slope_db_per_oct is None:
        return params
    with wave.open(BytesIO(render_sketch(replace(params, tilt_db=0.0), seed=seed))) as wav:
        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2") / 32768.0
        sound = parselmouth.Sound(samples, sampling_frequency=wav.getframerate())
    measures = extract_ltas_measures(sound)
    if measures is None or measures.spectral_slope_db_per_oct is None:
        raise SketchUnavailable("Untilted reference spectral slope unavailable")
    tilt = 3.7 * (measures.spectral_slope_db_per_oct - params.measured_slope_db_per_oct)
    return replace(params, tilt_db=min(24.0, max(0.0, tilt)))
