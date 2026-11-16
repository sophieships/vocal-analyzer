"""The reason codes each derived control is expected to raise, and no others."""

from __future__ import annotations

CONTROL_EXPECTED_WARNINGS: dict[str, frozenset[str]] = {
    "control-mp3-cmu-slt-a0001": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "speaker_similarity_disabled",
            "too_few_voiced_frames",
        }
    ),
    "control-mp3-32k-cmu-slt-a0001": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "speaker_similarity_disabled",
            "too_few_voiced_frames",
        }
    ),
    "control-mp3-64k-cmu-slt-a0001": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "speaker_similarity_disabled",
            "too_few_voiced_frames",
        }
    ),
    "control-mp3-128k-cmu-slt-a0001": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "speaker_similarity_disabled",
            "too_few_voiced_frames",
        }
    ),
    "control-mulaw-cmu-slt-a0001": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "speaker_similarity_disabled",
            "too_few_voiced_frames",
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
            "too_few_voiced_frames",
        }
    ),
    "control-22khz-cmu-clb-a0010": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
            "too_few_voiced_frames",
        }
    ),
    "control-noise-cmu-rms-a0010": frozenset(
        {
            "heuristic_detector",
            "incompatible_model",
            "low_snr",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
            "too_few_voiced_frames",
        }
    ),
    "control-noise-medium-cmu-rms-a0010": frozenset(
        {
            "heuristic_detector",
            "incompatible_model",
            "low_snr",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
            "too_few_voiced_frames",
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
            "too_few_voiced_frames",
        }
    ),
    "control-clipped-ravdess-actor01-neutral": frozenset(
        {
            "clipping_detected",
            "heuristic_detector",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
            "too_few_voiced_frames",
        }
    ),
    "control-clipped-hard-ravdess-actor01-neutral": frozenset(
        {
            "clipping_detected",
            "heuristic_detector",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
            "too_few_voiced_frames",
        }
    ),
    "control-clipped-soft-ravdess-actor01-neutral": frozenset(
        {
            "clipping_detected",
            "heuristic_detector",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
            "too_few_voiced_frames",
        }
    ),
    "control-short-cmu-slt-a0030": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
            "too_few_voiced_frames",
        }
    ),
    "control-short-100s-cmu-slt-a0030": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
            "too_few_voiced_frames",
        }
    ),
    "control-boundary-cmu-bdl-a0001-165hz": frozenset(
        {
            "heuristic_detector",
            "high_f0_suppression",
            "incompatible_model",
            "speaker_similarity_disabled",
            "too_few_voiced_frames",
        }
    ),
    "control-boundary-cmu-slt-a0001-170hz": frozenset(
        {
            "heuristic_detector",
            "incompatible_model",
            "speaker_similarity_disabled",
            "too_few_voiced_frames",
        }
    ),
    "control-high-f0-cmu-bdl-a0001-220hz": frozenset(
        {
            "heuristic_detector",
            "high_f0_burg_instability",
            "high_f0_suppression",
            "incompatible_model",
            "speaker_similarity_disabled",
            "too_few_voiced_frames",
        }
    ),
    "control-stereo-cmu-bdl-a0010": frozenset(
        {
            "heuristic_detector",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
            "too_few_voiced_frames",
        }
    ),
    "control-stereo-offset-cmu-bdl-a0010": frozenset(
        {
            "heuristic_detector",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
            "too_few_voiced_frames",
        }
    ),
    "control-room-mild-cmu-rms-a0010": frozenset(
        {
            "heuristic_detector",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
            "too_few_voiced_frames",
        }
    ),
    "control-room-heavy-cmu-rms-a0010": frozenset(
        {
            "heuristic_detector",
            "incompatible_model",
            "sibilant_low_coverage",
            "speaker_similarity_disabled",
            "too_few_voiced_frames",
        }
    ),
}
