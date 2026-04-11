"""Main analysis orchestrator."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final

import parselmouth

from vocal_analyzer.engine.audio import (
    UnusableAudioError,
    load_audio,
    preprocess_audio,
    validate_audio,
)
from vocal_analyzer.engine.formant_analysis import prepare_formant_analysis
from vocal_analyzer.engine.formants import FormantAnalysisMode, extract_formants
from vocal_analyzer.engine.harmonicity import extract_hnr
from vocal_analyzer.engine.intensity import extract_intensity
from vocal_analyzer.engine.pitch import extract_pitch
from vocal_analyzer.engine.quality import SNR_WARNING_THRESHOLD_DB, estimate_snr_db
from vocal_analyzer.engine.voice_quality import (
    HIGH_F0_SUPPRESSION_HZ,
    extract_corrected_voice_quality,
    extract_cpps,
)
from vocal_analyzer.models.results import AnalysisResult, FormantResult

# Below this sample rate the Nyquist is 8 kHz; Burg formant tracking and the
# H1-H2 / H1-A3 corrections are not physically meaningful, so the analyzer
# skips the resonance and voice-quality pipelines entirely. The CLI render
# helper imports this constant to keep its "skipped" placeholder copy in sync
# with what the analyzer actually did.
LOW_SAMPLE_RATE_SKIP_HZ: Final[int] = 16_000


@dataclass
class AnalysisConfig:
    """Configuration for analysis parameters."""

    pitch_floor: float = 75.0
    pitch_ceiling: float = 600.0
    max_formant: float | None = None
    formant_mode: FormantAnalysisMode = "both"
    adaptive_pitch: bool = True
    optimize_formant_ceiling: bool = True
    preprocess: bool = True


def _build_measurement_warnings(
    *,
    pitch_median_hz: float,
    f1_median_hz: float | None,
    has_voice_quality: bool,
    sample_rate_hz: int,
    estimated_snr_db: float | None = None,
) -> list[str]:
    """Return scientific caution messages for unstable measurement conditions."""
    warnings: list[str] = []
    low_sample_rate = sample_rate_hz < LOW_SAMPLE_RATE_SKIP_HZ
    if low_sample_rate:
        warnings.append(
            "Sample rate is below 16 kHz; resonance and voice-quality metrics were "
            "skipped because formant and harmonic estimates are unreliable below an "
            "8 kHz Nyquist."
        )
    # The Burg and source-filter warnings only make sense when formants were
    # actually extracted; below 16 kHz the analyzer skips that pipeline so the
    # "treat resonance estimates cautiously" note would misleadingly imply
    # resonance estimates exist.
    if not low_sample_rate and pitch_median_hz > 200.0:
        warnings.append(
            "High F0 can reduce Burg formant accuracy, so treat resonance estimates cautiously."
        )
    if pitch_median_hz > HIGH_F0_SUPPRESSION_HZ and has_voice_quality:
        warnings.append(
            f"Voice-quality measures above {HIGH_F0_SUPPRESSION_HZ:.0f} Hz are less "
            "reliable for gender discrimination and should be treated descriptively."
        )
    if (
        not low_sample_rate
        and f1_median_hz is not None
        and f1_median_hz > 0
        and pitch_median_hz > (0.8 * f1_median_hz)
    ):
        warnings.append(
            "F0 is close to F1, which increases source-filter coupling and can bias formant "
            "and voice-quality measurements."
        )
    # SNR warning per Bridge2AI Voice Consortium (Awan et al. 2024). The
    # message must explicitly call out which measurements are affected
    # vs not — F0 and formants stay usable across recording conditions,
    # only voice-quality and HNR are biased. Per #74 this is
    # informational only, never gates any metric.
    if (
        estimated_snr_db is not None
        and estimated_snr_db < SNR_WARNING_THRESHOLD_DB
    ):
        warnings.append(
            f"Recording appears noisy (SNR ≈ {estimated_snr_db:.0f} dB). "
            "Pitch and formant measures remain usable, but voice-quality "
            "and HNR values may be biased."
        )
    return warnings


def analyze_sound(
    sound: parselmouth.Sound,
    config: AnalysisConfig | None = None,
    file_path: str = "<unknown>",
) -> AnalysisResult:
    """Run full analysis on an already-loaded Sound object.

    This is the core analysis function — no file I/O, just computation.
    Useful for testing and programmatic use.
    """
    config = config or AnalysisConfig()

    audio_info = validate_audio(sound, Path(file_path))
    if config.preprocess:
        sound = preprocess_audio(sound)
    pitch_result, voiced_info = extract_pitch(
        sound,
        pitch_floor=config.pitch_floor,
        pitch_ceiling=config.pitch_ceiling,
        adaptive=config.adaptive_pitch,
    )
    if len(voiced_info.voiced_times) == 0:
        raise UnusableAudioError(
            "Recording contains no voiced audio and cannot be analyzed reliably."
        )
    # SNR estimation depends on the pitch tracker's voiced/unvoiced
    # decision (see quality.py docstring), so it must run after
    # extract_pitch — and after the no-voiced-audio guard above, since
    # the estimator needs at least some voiced frames to anchor against.
    audio_info.estimated_snr_db = estimate_snr_db(sound, voiced_info.voiced_times)
    if audio_info.sample_rate < LOW_SAMPLE_RATE_SKIP_HZ:
        # Below an 8 kHz Nyquist, Burg formant tracking and the H1-H2 / H1-A3
        # corrections are not physically meaningful. Skip them entirely so the
        # renderers show the dedicated "skipped — sample rate below 16 kHz"
        # placeholder (see cli/_voice_quality_render.py) instead of reporting
        # numbers the pipeline already knows are unreliable.
        formant_result = FormantResult()
        voice_quality = None
    else:
        formant_analysis = prepare_formant_analysis(
            sound,
            pitch_median_hz=pitch_result.median,
            max_formant=config.max_formant,
            optimize_ceiling=config.optimize_formant_ceiling,
            voiced_times=voiced_info.voiced_times,
        )
        formant_result = extract_formants(
            sound,
            voiced_info=voiced_info,
            pitch_median_hz=pitch_result.median,
            max_formant=config.max_formant,
            mode=config.formant_mode,
            optimize_ceiling=config.optimize_formant_ceiling,
            analysis=formant_analysis,
        )
        voice_quality = extract_corrected_voice_quality(
            sound,
            pitch_median_hz=pitch_result.median,
            formant=formant_analysis.formant,
            voiced_times=voiced_info.voiced_times,
        )
    if audio_info.sample_rate >= LOW_SAMPLE_RATE_SKIP_HZ:
        cpps_db = extract_cpps(sound)
        if voice_quality is not None and cpps_db is not None:
            voice_quality = replace(voice_quality, cpps_db=cpps_db)
    effective_pitch_floor = (
        pitch_result.effective_floor_hz
        if pitch_result.effective_floor_hz is not None
        else config.pitch_floor
    )
    hnr_result = extract_hnr(sound, min_pitch=effective_pitch_floor)
    intensity_result = extract_intensity(sound, min_pitch=effective_pitch_floor)
    primary_formants = formant_result.primary_aggregate()
    measurement_warnings = _build_measurement_warnings(
        pitch_median_hz=pitch_result.median,
        f1_median_hz=primary_formants.f1_median if primary_formants is not None else None,
        has_voice_quality=voice_quality is not None,
        sample_rate_hz=audio_info.sample_rate,
        estimated_snr_db=audio_info.estimated_snr_db,
    )
    if voice_quality is None and audio_info.sample_rate >= LOW_SAMPLE_RATE_SKIP_HZ:
        measurement_warnings.append(
            "Voice-quality extraction was unsuccessful for this recording."
        )
    if intensity_result.mean_db is None:
        measurement_warnings.append(
            "Intensity measurement was unsuccessful for this recording."
        )

    return AnalysisResult(
        audio_info=audio_info,
        pitch=pitch_result,
        formants=formant_result,
        harmonicity=hnr_result,
        intensity=intensity_result,
        voice_quality=voice_quality,
        measurement_warnings=measurement_warnings,
        spectral_tilt=(
            voice_quality.raw_h1_h2_db
            if voice_quality is not None
            and not voice_quality.raw_h1_h2_suppressed_at_high_f0
            else None
        ),
        voiced_times=voiced_info.voiced_times,
    )


def analyze_file(
    file_path: Path,
    config: AnalysisConfig | None = None,
) -> AnalysisResult:
    """Load an audio file and run full analysis.

    This is the main entry point for file-based analysis.
    """
    sound = load_audio(file_path)
    return analyze_sound(sound, config=config, file_path=str(file_path))
