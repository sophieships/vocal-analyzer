"""The speaker scale factor fitted from harmonic levels against envelope templates."""

from pathlib import Path

import numpy as np
import parselmouth
import pytest

from benchmarks.resonance_scale.reference import (
    HarmonicFrames,
    fit_resonance_scale,
    frame_costs,
    packaged_templates,
    scale_from_costs,
    voiced_harmonic_frames,
)
from benchmarks.tube.corpus import Speaker, render_sentence
from vocal_analyzer.engine.analyzer import AnalysisConfig, analyze_file, analyze_sound
from vocal_analyzer.engine.audio import preprocess_audio
from vocal_analyzer.engine.pitch import PitchFrameTrack, extract_pitch_frame_track
from vocal_analyzer.engine.resonance_scale import measure_resonance_scale
from vocal_analyzer.models.resonance_scale import ResonanceScaleResult
from vocal_analyzer.models.results import AnalysisResult

BINS = 330
ORIGIN = np.log(80.0)
STEP = np.log(2.0) / 48


def test_packaged_templates_reject_writes() -> None:
    with pytest.raises(ValueError, match="read-only"):
        packaged_templates()[0, 0] = 0.0


def _lattice_pitch(steps: int) -> float:
    """A pitch the estimator represents exactly: a whole number of quarter grid bins
    above 80 Hz."""
    return float(80.0 * 2 ** (steps / 192))


def _templates() -> np.ndarray:
    """Three smooth made-up envelopes: peaks in dB at different grid bins."""
    grid = np.arange(BINS)
    peaks = ((90, 150, 200), (70, 190, 230), (110, 135, 215))
    return np.stack(
        [sum(30.0 * np.exp(-0.5 * ((grid - p) / 9.0) ** 2) for p in centers) for centers in peaks]
    ).astype(np.float32)


def _frames(
    templates: np.ndarray,
    shift_bins: int,
    f0_hz: float,
    count: int,
    *,
    gain_db: float = 0.0,
    tilt_db: float = 0.0,
) -> HarmonicFrames:
    """Frames whose harmonic levels follow the templates shifted up by ``shift_bins``,
    each with its own random gain and tilt plus a common ``gain_db`` and ``tilt_db``."""
    rng = np.random.default_rng(7)
    k = np.arange(1, 65)
    keep = (k * f0_hz >= 150.0) & (k * f0_hz <= 5500.0)
    log_hz = np.where(keep, np.log(k * f0_hz), 0.0)
    position = (log_hz - ORIGIN) / STEP - shift_bins
    levels = []
    for frame in range(count):
        envelope = np.interp(position, np.arange(BINS), templates[frame % len(templates)])
        gain = rng.uniform(-20.0, 20.0) + gain_db
        tilt = rng.uniform(-12.0, 4.0) + tilt_db
        levels.append(np.where(keep, envelope + gain + tilt * (log_hz - np.log(1000.0)), 0.0))
    return HarmonicFrames(
        np.full(count, f0_hz),
        np.array(levels, dtype=np.float32),
        np.tile(keep, (count, 1)),
    )


@pytest.mark.parametrize("pitch_steps", [88, 292])  # 109.9 Hz and 229.6 Hz
@pytest.mark.parametrize("shift_bins", [5, -7])
def test_recovers_a_known_shift_at_two_pitches(pitch_steps: int, shift_bins: int) -> None:
    frames = _frames(_templates(), shift_bins, _lattice_pitch(pitch_steps), 600)

    measured = fit_resonance_scale(frames, _templates(), voiced_s=6.0, min_variety=0.0)

    assert not isinstance(measured, str)
    assert measured.scale == pytest.approx(2 ** (shift_bins / 48), rel=0.002)
    assert measured.interval_low <= measured.scale <= measured.interval_high
    assert measured.fit_rms_db == pytest.approx(0.0, abs=0.05)
    assert measured.voiced_s == 6.0


@pytest.mark.parametrize("f0_hz", [110.0, 230.0])
def test_a_pitch_between_lattice_points_moves_the_estimate_under_a_quarter_bin(
    f0_hz: float,
) -> None:
    measured = fit_resonance_scale(
        _frames(_templates(), 5, f0_hz, 600), _templates(), voiced_s=6.0, min_variety=0.0
    )

    assert not isinstance(measured, str)
    # 2 ** (5 / 48) = 1.0749; a quarter of a bin is 0.36 %.
    assert measured.scale == pytest.approx(1.0749, rel=0.0036)


def test_common_gain_and_tilt_leave_the_estimate_unchanged() -> None:
    plain = fit_resonance_scale(
        _frames(_templates(), 5, 165.0, 600), _templates(), voiced_s=6.0, min_variety=0.0
    )
    offset = fit_resonance_scale(
        _frames(_templates(), 5, 165.0, 600, gain_db=-17.0, tilt_db=-9.0),
        _templates(),
        voiced_s=6.0,
        min_variety=0.0,
    )

    assert not isinstance(plain, str) and not isinstance(offset, str)
    assert offset.scale == plain.scale


def test_one_template_gives_a_variety_of_one_and_three_give_three() -> None:
    templates = _templates()
    single = fit_resonance_scale(
        _frames(templates[:1], 3, 165.0, 600), templates, voiced_s=6.0, min_variety=0.0
    )
    mixed = fit_resonance_scale(
        _frames(templates, 3, 165.0, 600), templates, voiced_s=6.0, min_variety=0.0
    )

    assert not isinstance(single, str) and not isinstance(mixed, str)
    assert single.template_variety == pytest.approx(1.0, abs=0.01)
    assert mixed.template_variety == pytest.approx(3.0, abs=0.01)


def _direct_costs(frames: HarmonicFrames, templates: np.ndarray, shifts: np.ndarray) -> np.ndarray:
    """Per frame and shift: read each shifted template at the harmonics, remove the
    least-squares gain and tilt from the difference, keep the smallest mean square."""
    out = np.empty((len(frames), len(shifts)))
    for t in range(len(frames)):
        keep = frames.mask[t]
        u = np.log(frames.f0_hz[t]) + np.log(np.arange(1, 65)[keep])
        a = frames.level_db[t][keep].astype(float)
        design = np.stack([np.ones_like(u), u], axis=1)
        for s, shift in enumerate(shifts):
            position = (u - ORIGIN) / STEP - shift
            base = np.floor(position).astype(int)
            frac = position - base
            best = np.inf
            for template in templates.astype(float):
                lo = np.where((base >= 0) & (base < BINS), template[np.clip(base, 0, BINS - 1)], 0)
                hi_index = base + 1
                hi = np.where(
                    (hi_index >= 0) & (hi_index < BINS), template[np.clip(hi_index, 0, BINS - 1)], 0
                )
                diff = a - (lo * (1 - frac) + hi * frac)
                fit, *_ = np.linalg.lstsq(design, diff, rcond=None)
                best = min(best, float(((diff - design @ fit) ** 2).mean()))
            out[t, s] = best
    return out


def test_fast_costs_equal_the_direct_computation() -> None:
    rng = np.random.default_rng(3)
    templates = rng.normal(0.0, 10.0, (4, BINS)).astype(np.float32)
    frames = HarmonicFrames(
        *(
            np.concatenate(
                [
                    getattr(_frames(_templates(), 2, _lattice_pitch(steps), 3), name)
                    for steps in (48, 375)  # 95.1 Hz and 309.8 Hz
                ]
            )
            for name in ("f0_hz", "level_db", "mask")
        )
    )
    shifts = np.array([-24, -3, 0, 4, 24])

    fast, _ = frame_costs(frames, templates, shifts)

    np.testing.assert_allclose(fast, _direct_costs(frames, templates, shifts), rtol=1e-3)


def test_fewer_than_three_seconds_of_frames_has_no_estimate() -> None:
    assert (
        fit_resonance_scale(_frames(_templates(), 0, 165.0, 299), _templates(), voiced_s=2.99)
        == "too_few_voiced_frames"
    )


def test_a_shift_beyond_the_search_range_has_no_estimate() -> None:
    assert (
        fit_resonance_scale(_frames(_templates(), 40, 165.0, 600), _templates(), voiced_s=6.0)
        == "scale_out_of_range"
    )


def _costs(curve: list[float], templates: int = 8) -> tuple[np.ndarray, np.ndarray]:
    """300 frames that each cost ``curve`` over the 49 shifts, frame t won by template
    t mod ``templates`` at every shift: a summed curve of 300 times ``curve`` and a template
    variety of ``templates``."""
    cost = np.tile(np.asarray(curve, dtype=np.float32), (300, 1))
    best = np.tile((np.arange(300) % templates)[:, None], (1, 49)).astype(np.int16)
    return cost, best


def _curve(competitors: dict[int, float], best: int = 24) -> list[float]:
    """A cost of 10 at each of the 49 shifts but the best, 0, and the competitors given."""
    curve = [10.0] * 49
    curve[best] = 0.0
    for index, cost in competitors.items():
        curve[index] = cost
    return curve


def _from_curve(curve: list[float], templates: int = 8) -> ResonanceScaleResult | str:
    return scale_from_costs(*_costs(curve, templates), templates, voiced_s=3.0)


def test_a_curve_with_one_minimum_gives_its_scale() -> None:
    # The best is shift 0 with equal neighbors, so the scale is 1 and the fit exact.
    measured = _from_curve(_curve({}))

    assert not isinstance(measured, str)
    assert (measured.scale, measured.interval_low, measured.interval_high) == (1.0, 1.0, 1.0)
    assert (measured.fit_rms_db, measured.template_variety, measured.voiced_s) == (0.0, 8.0, 3.0)


def test_a_second_minimum_eight_bins_away_withholds_below_a_margin_of_three_tenths() -> None:
    # A cost of 2.9 against a depth of 10 is a margin of 0.29; 3.1 is 0.31.
    assert _from_curve(_curve({32: 2.9})) == "competing_scale_minimum"
    assert _from_curve(_curve({16: 2.9})) == "competing_scale_minimum"
    assert not isinstance(_from_curve(_curve({32: 3.1})), str)


def test_a_margin_of_exactly_three_tenths_keeps_the_scale() -> None:
    # 300 frames at 3 and at 10 sum to 900 and 3,000, and 900 / 3,000 is the float 0.3.
    measured = _from_curve(_curve({32: 3.0}))

    assert not isinstance(measured, str)
    assert measured.scale == 1.0


def test_a_second_minimum_seven_bins_away_does_not_compete() -> None:
    measured = _from_curve(_curve({31: 2.9}))

    assert not isinstance(measured, str)
    assert measured.scale == 1.0


def test_a_run_of_equal_costs_competes_as_one_minimum() -> None:
    assert _from_curve(_curve({34: 2.9, 35: 2.9, 36: 2.9})) == "competing_scale_minimum"


def test_a_margin_that_rounds_to_three_tenths_but_is_below_withholds() -> None:
    # 2.9996 of a depth of 10 is a margin of 0.29996.
    assert _from_curve(_curve({32: 2.9996})) == "competing_scale_minimum"


def test_the_range_and_variety_reasons_come_before_a_competing_minimum() -> None:
    # Best at the lowest shift with a competitor at margin 0.1; then the best inside the range,
    # the same competitor and every frame won by one template.
    assert _from_curve(_curve({24: 1.0}, best=0)) == "scale_out_of_range"
    assert _from_curve(_curve({32: 1.0}), templates=1) == "too_little_sound_variety"


def test_audio_below_16_khz_has_no_estimate() -> None:
    sound = parselmouth.Sound(np.zeros((1, 8000)), sampling_frequency=8000.0)
    track = PitchFrameTrack(np.zeros(99), np.arange(99) * 0.01 + 0.01, 75.0, 600.0)

    assert measure_resonance_scale(sound, track) == "sample_rate_below_16khz"


@pytest.mark.parametrize(
    ("rate", "reason"), [(11025, "sample_rate_below_16khz"), (22050, "too_few_voiced_frames")]
)
def test_fractional_pitch_hops_without_preprocessing(rate: int, reason: str) -> None:
    samples = np.sin(2 * np.pi * 175 * np.arange(2 * rate) / rate)
    result = analyze_sound(
        parselmouth.Sound(samples, rate), config=AnalysisConfig(preprocess=False)
    )
    assert result.metric_evidence["resonance_scale"].reasons == (reason,)


def test_one_sustained_vowel_has_no_estimate() -> None:
    # Six seconds of one fixed spectrum: 140 Hz harmonics with a 1/k source through three
    # resonances at 730, 1,090 and 2,440 Hz.
    seconds = np.arange(6 * 16_000) / 16_000
    samples = np.zeros(len(seconds))
    for k in range(1, 56):
        hz = 140.0 * k
        gain = 1.0 / k
        for center, width in ((730.0, 70.0), (1090.0, 90.0), (2440.0, 120.0)):
            gain *= center**2 / abs(center**2 - hz**2 + 1j * width * hz)
        samples += gain * np.sin(2 * np.pi * hz * seconds)
    sound = parselmouth.Sound(0.1 * samples / np.abs(samples).max(), sampling_frequency=16_000.0)

    measured = measure_resonance_scale(sound, extract_pitch_frame_track(sound))

    assert measured == "too_little_sound_variety"


def _speaker_wav(path: Path, length_cm: float) -> Path:
    speaker = Speaker(f"tube-spk-{length_cm:g}cm-165hz-modal", length_cm, 165.0, "modal")
    renders = [render_sentence(speaker, index) for index in range(4)]
    samples = np.concatenate([render.samples for render in renders])
    parselmouth.Sound(samples, 48_000.0).save(str(path), "WAV")
    return path


@pytest.fixture(scope="module")
def speaker_files(tmp_path_factory: pytest.TempPathFactory) -> dict[float, Path]:
    folder = tmp_path_factory.mktemp("tube-speakers")
    return {length: _speaker_wav(folder / f"{length:g}cm.wav", length) for length in (17.0, 14.0)}


def test_shorter_tube_speaker_reads_higher_by_the_length_ratio(
    speaker_files: dict[float, Path],
) -> None:
    # With the competing-minimum rule off: the 17 cm voice's curve has a second minimum at a
    # margin of 0.21, which the next test is about.
    scales = {}
    for length, path in speaker_files.items():
        sound = preprocess_audio(parselmouth.Sound(str(path)))
        frames, voiced_s = voiced_harmonic_frames(sound, extract_pitch_frame_track(sound))
        measured = fit_resonance_scale(
            frames, packaged_templates(), voiced_s=voiced_s, min_margin=0.0
        )
        assert not isinstance(measured, str)
        scales[length] = measured.scale

    assert scales[14.0] / scales[17.0] == pytest.approx(17.0 / 14.0, rel=0.05)


def test_a_tube_voice_whose_curve_has_a_close_second_minimum_has_no_estimate(
    speaker_files: dict[float, Path],
) -> None:
    sound = preprocess_audio(parselmouth.Sound(str(speaker_files[17.0])))

    assert (
        measure_resonance_scale(sound, extract_pitch_frame_track(sound))
        == "competing_scale_minimum"
    )
    result = analyze_file(speaker_files[17.0])
    assert result.resonance_scale is None
    assert result.metric_evidence["resonance_scale"].reasons == ("competing_scale_minimum",)


def test_analysis_carries_the_block_through_its_payload(speaker_files: dict[float, Path]) -> None:
    result = analyze_file(speaker_files[14.0])

    block = result.to_dict()["resonance_scale"]
    assert set(block) == {
        "scale",
        "interval_low",
        "interval_high",
        "voiced_s",
        "fit_rms_db",
        "template_variety",
    }
    assert block["interval_low"] <= block["scale"] <= block["interval_high"]
    assert block["voiced_s"] == pytest.approx(8.03, abs=0.01)
    assert "resonance_scale" not in result.metric_evidence
    assert AnalysisResult.from_dict(result.to_dict()).resonance_scale == result.resonance_scale
