"""Lazy optional rendering of target sketches."""

from typing import cast

from .sketch import SketchParams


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
        name="sketch",
        f0=params.f0_hz,
        formants=formants,
        bandwidths=params.bandwidths_hz,
        oq=params.oq,
        tl=params.tilt_db,
        ah=params.ah_db,
        flutter=0.0,
        jitter=0.0,
        shimmer=0.0,
    )
    duration = params.duration_s
    if params.vowel is not None:
        track = klattwerk.vowel_track(profile, params.vowel, duration, ramp=0.04)
    else:
        track = profile.track(duration)
        track.set(
            "f0",
            [
                (0.0, profile.f0 * 0.99),
                (duration * 0.1, profile.f0 * 1.025),
                (duration, profile.f0 * 0.975),
            ],
        )
        ramp = min(0.04, 0.2 * duration)
        for name, level in (("av", profile.av), ("ah", profile.ah)):
            track.set(
                name,
                [
                    (0.0, 0.0),
                    (ramp, level),
                    (duration - ramp, level),
                    (duration, 0.0),
                ],
            )
    config = klattwerk.SynthConfig()
    samples = klattwerk.synthesize(track, config, seed=seed)
    return cast(bytes, klattwerk.render_wav_bytes(samples, config.sample_rate))
