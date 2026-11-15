"""Plain-language tooltip text for each display metric.

The dashboard renders these as `[role=tooltip]` hovers; the HTML report can
use them as `<title>` attributes; the user docs' glossary renders them at
build time. Keep them short and avoid coaching language: describe what the
metric is, not what to do about it.

This module imports nothing, so the docs build can read it without the
analysis dependencies.
"""

from typing import Final

TOOLTIPS: Final[dict[str, str]] = {
    "f0": (
        "Median fundamental frequency. One of the strongest acoustic "
        "correlates of gender perception, shown here as a descriptive cue "
        "rather than a verdict."
    ),
    "formant_dispersion": (
        "Whole-recording proxy for apparent vocal-tract size and resonance. "
        "Lower dispersion reflects a longer apparent vocal tract; higher "
        "dispersion reflects a shorter one. Useful for trend tracking, but "
        "less directly validated for perception than speaking F0."
    ),
    "pitch_expressiveness": (
        "Standard deviation of F0 in semitones. A measure of how much pitch varies during speech."
    ),
    "pitch_range": (
        "Lowest and highest voiced F0 detected in the recording. Sensitive "
        "to occasional creak or falsetto frames; the F0 distribution tile "
        "gives a more stable view."
    ),
    "f0_distribution": (
        "5th percentile, median, and 95th percentile voiced F0, plus the "
        "interquartile range. More stable than raw min/max."
    ),
    "f0_tilt_coherence": (
        "Compares where your median F0 sits in the active profile's pitch "
        "bands with where your spectral tilt sits in its spectral-tilt bands. "
        "Each position runs in a straight line from 0 at the bottom of the "
        "masculine band to 1 at the top of the feminine band, and the score "
        "is 1 minus the gap between the two positions. Descriptive "
        "correlation cue, not a perception verdict."
    ),
    "pitch_dynamism_quotient": (
        "Pitch Dynamism Quotient (SD / mean). A scale-invariant measure "
        "of pitch variability shown as a descriptive cue."
    ),
    "percentage_voiced": (
        "Fraction of the recording that contained voiced speech. Long pauses "
        "or unvoiced sections lower this number."
    ),
    "vtl_cm": (
        "Apparent vocal tract length: the speed of sound (35,000 cm/s) "
        "divided by twice the formant dispersion. It is the dispersion in "
        "another unit, shown as a concrete way to track resonance changes."
    ),
    "hnr_db": (
        "Harmonics-to-noise ratio. Higher values mean a cleaner, more "
        "periodic signal; lower values mean more noise or roughness."
    ),
    "cpps_db": (
        "Cepstral peak prominence (smoothed). Measures vocal periodicity "
        "and clarity. Higher values indicate clearer, more periodic "
        "voicing."
    ),
    "alpha_ratio": (
        "Alpha ratio (LTAS). Mean energy 1-5 kHz minus mean energy "
        "50 Hz-1 kHz, in dB. Higher values indicate more high-frequency "
        "energy — often correlated with brighter, less breathy voice."
    ),
    "hammarberg_index": (
        "Hammarberg index (LTAS). Max level 0-2 kHz minus max level "
        "2-5 kHz, in dB. Higher values indicate stronger low-band energy "
        "relative to high-band."
    ),
    "spectral_slope": (
        "Spectral slope of the long-term average spectrum, dB per octave "
        "across 100 Hz-5 kHz. More-negative values indicate steeper "
        "roll-off at higher frequencies."
    ),
    "jitter_local": (
        "Praat local jitter. Cycle-to-cycle period perturbation reported "
        "as a descriptive percentage; it is sensitive to pitch tracking, "
        "noise, and recording conditions."
    ),
    "shimmer_local": (
        "Praat local shimmer. Cycle-to-cycle amplitude perturbation reported "
        "as a descriptive percentage; it is sensitive to pitch tracking, "
        "noise, and recording conditions."
    ),
    "sibilant_cog": (
        "Center of gravity for /s/-like high-frequency frication. Higher "
        "values indicate more high-frequency concentration."
    ),
    "sibilant_spread": (
        "Spectral spread around the sibilant center of gravity. "
        "Higher values indicate a broader frication spectrum."
    ),
    "sibilant_skewness": (
        "Spectral skewness of sibilant-like frication. Describes "
        "asymmetry of the detected frication spectrum."
    ),
    "sibilant_kurtosis": (
        "Spectral kurtosis of sibilant-like frication. Describes "
        "how peaked or flat the detected frication spectrum is."
    ),
    "voice_quality": (
        "Spectral-tilt-based voice-quality cue. Higher values often "
        "correspond to a breathier source. Shown as a descriptive cue, "
        "not overlaid on a reference band."
    ),
    "voice_quality_high_f0": (
        "Voice quality shown as a descriptive cue. Above a median pitch of 175 Hz, "
        "this measure depends more on the vowel being spoken and is less certain."
    ),
    "voice_quality_perception": (
        "PVQD-validated model prediction of CAPE-V voice-quality ratings. "
        "Typical held-out error (MAE) on PVQD describes population performance, "
        "not a per-recording interval. This is "
        "not a perceived-gender score."
    ),
    "f1_median": "Median first-formant frequency across voiced frames.",
    "f2_median": "Median second-formant frequency across voiced frames.",
    "f3_median": "Median third-formant frequency across voiced frames.",
    "f4_median": "Median fourth-formant frequency across voiced frames.",
    "formant_ceiling_hz": (
        "Upper frequency limit used for formant tracking. Adapted to the speaker when possible."
    ),
    "num_voiced_frames": (
        "Number of analysis frames with detected voicing used for the "
        "whole-recording formant medians."
    ),
    "duration_seconds": "Total length of the audio file in seconds.",
    "sample_rate": "Sample rate of the audio file in Hz.",
    "per_vowel_coverage": (
        "Per-vowel coverage: number of detected vowel segments and vowel "
        "classes weighted into the per-vowel formant aggregate, with the "
        "mean stability score across segments."
    ),
    "speaker_similarity": (
        "Cosine similarity between this recording's speaker embedding and "
        "an enrolled reference you chose. Descriptive tracking cue only — "
        "not speaker verification, not a judgement of the voice, and not a "
        "substitute for acoustic measures."
    ),
}
