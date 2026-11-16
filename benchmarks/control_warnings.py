"""The reason codes each derived control is expected to raise, and no others."""

from __future__ import annotations

CONTROL_EXPECTED_WARNINGS: dict[str, frozenset[str]] = {
    "control-mp3-cmu-slt-a0001": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "speaker_similarity_disabled",
        }
    ),
    "control-mp3-32k-cmu-slt-a0001": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "speaker_similarity_disabled",
        }
    ),
    "control-mp3-64k-cmu-slt-a0001": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "speaker_similarity_disabled",
        }
    ),
    "control-mp3-128k-cmu-slt-a0001": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "speaker_similarity_disabled",
        }
    ),
    "control-mulaw-cmu-slt-a0001": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "speaker_similarity_disabled",
        }
    ),
    "control-low-sr-cmu-clb-a0010": frozenset(
        {
            "incompatible_model",
            "insufficient_data",
            "sample_rate_below_16khz",
            "speaker_similarity_disabled",
        }
    ),
    "control-16khz-cmu-clb-a0010": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    "control-22khz-cmu-clb-a0010": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    "control-noise-cmu-rms-a0010": frozenset(
        {
            "heuristic_detector",
            "incompatible_model",
            "low_snr",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    "control-noise-medium-cmu-rms-a0010": frozenset(
        {
            "heuristic_detector",
            "incompatible_model",
            "low_snr",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    # The flatness gate rejects the added noise itself (#565), but at this level
    # the noise masks the utterance's one /s/ and makes a weak stretch near 0.8 s
    # pass as a single sibilant segment instead.
    "control-noise-heavy-cmu-rms-a0010": frozenset(
        {
            "incompatible_model",
            "low_snr",
            "no_sibilant_detected",
            "speaker_similarity_disabled",
        }
    ),
    "control-clipped-ravdess-actor01-neutral": frozenset(
        {
            "clipping_detected",
            "heuristic_detector",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    "control-clipped-hard-ravdess-actor01-neutral": frozenset(
        {
            "clipping_detected",
            "heuristic_detector",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    "control-clipped-soft-ravdess-actor01-neutral": frozenset(
        {
            "clipping_detected",
            "heuristic_detector",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    "control-short-cmu-slt-a0030": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    "control-short-100s-cmu-slt-a0030": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    "control-boundary-cmu-bdl-a0001-165hz": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "speaker_similarity_disabled",
        }
    ),
    "control-boundary-cmu-slt-a0001-170hz": frozenset(
        {"heuristic_detector", "incompatible_model", "speaker_similarity_disabled"}
    ),
    "control-high-f0-cmu-bdl-a0001-220hz": frozenset(
        {
            "heuristic_detector",
            "high_f0_burg_instability",
            "high_f0_suppression",
            "incompatible_model",
            "speaker_similarity_disabled",
        }
    ),
    "control-stereo-cmu-bdl-a0010": frozenset(
        {
            "heuristic_detector",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    "control-stereo-offset-cmu-bdl-a0010": frozenset(
        {
            "heuristic_detector",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    "control-room-mild-cmu-rms-a0010": frozenset(
        {
            "heuristic_detector",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
    "control-room-heavy-cmu-rms-a0010": frozenset(
        {
            "heuristic_detector",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
        }
    ),
}
