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
    # The three band metrics' sentences are also Settings' and Practice's explain sheets
    # (catalog.json ``tooltips``), so they speak to the person practicing.
    "f0": (
        "How high or low your voice sits, as the middle of your speaking pitch across a recording."
    ),
    "formant_dispersion": (
        "How bright or dark your voice sounds, as one number for a whole recording. Higher "
        "is brighter. In Display, choose cm to show it as apparent tract length."
    ),
    "pitch_expressiveness": (
        "How much your pitch moves while you speak, in semitones. Every reference profile starts "
        "with the same band, because expressiveness has no masculine or feminine range; you can "
        "change it in Settings."
    ),
    "pitch_range": (
        "The gap in Hz between the 5th and 95th percentiles of voiced pitch, "
        "covering the middle 90% of detected pitch values."
    ),
    "pitch_range_v1": "The gap in Hz between the lowest and highest voiced pitches.",
    "f0_distribution": (
        "The 5th percentile, median and 95th percentile of your pitch, with the spread of the "
        "middle half. Steadier than the lowest and highest values."
    ),
    "f0_tilt_coherence": (
        "Compares where your median pitch sits in your profile's pitch bands with where your "
        "H1\u2013H2 voice-quality value sits in its tilt bands. 1 means the same position and 0 "
        "the furthest apart. It is the project's own measure; no study links it to how "
        "listeners hear a voice."
    ),
    "pitch_dynamism_quotient": (
        "How much your pitch varies, as its standard deviation divided by its mean. Like "
        "Expressiveness it measures variation, on a scale that doesn't depend on how high "
        "your voice is."
    ),
    "percentage_voiced": (
        "The share of the recording in which a pitch was found. Pauses and whispered or "
        "unvoiced sounds lower it."
    ),
    "vtl_cm": (
        "The length in centimeters of an idealized tube with the same formant spacing. "
        "It is the speed of sound divided by twice the dispersion. Shorter is brighter."
    ),
    "hnr_db": (
        "Harmonics-to-noise ratio: how much of the voiced sound is regular vibration. Higher "
        "is clearer; breathiness, roughness and background noise lower it."
    ),
    "cpps_db": (
        "Smoothed cepstral peak prominence: how strongly the voice's repeating pattern stands "
        "out. Higher is clearer; breathy voices read lower."
    ),
    "alpha_ratio": (
        "The average level from 1 to 5 kHz minus the average level from 50 Hz to 1 kHz, in "
        "dB, from the long-term average spectrum. Higher means more high-frequency energy, "
        "which often goes with a brighter, less breathy voice."
    ),
    "hammarberg_index": (
        "The strongest level below 2 kHz minus the strongest level between 2 and 5 kHz, in "
        "dB, from the long-term average spectrum. Higher means the low frequencies dominate "
        "more."
    ),
    "spectral_slope": (
        "How fast the long-term average spectrum falls from 100 Hz to 5 kHz, in dB per "
        "octave. More negative means the high frequencies are weaker."
    ),
    "jitter_local": (
        "How much the length of each vibration differs from the next, as a percentage. It "
        "rises with noise and pitch-tracking errors, so read it as a description of this "
        "recording."
    ),
    "shimmer_local": (
        "How much the loudness of each vibration differs from the next, as a percentage. It "
        "rises with noise and pitch-tracking errors, so read it as a description of this "
        "recording."
    ),
    "sibilant_cog": (
        "The average frequency of the hiss in /s/-like sounds. Higher sounds sharper."
    ),
    "sibilant_spread": (
        "How widely the hiss's energy is spread around its center of gravity. Higher is broader."
    ),
    "sibilant_skewness": "Whether the hiss's energy leans toward lower or higher frequencies.",
    "sibilant_kurtosis": (
        "How peaked the hiss's spectrum is. Higher usually means a sharper peak, though energy far "
        "from the center raises it too."
    ),
    "voice_quality": (
        "The level of the first harmonic against a higher part of the spectrum, in dB. Higher "
        "values often go with a breathier voice. It has no reference ranges."
    ),
    "voice_quality_high_f0": (
        "The level of the first harmonic against a higher part of the spectrum, in dB. Above "
        "a median pitch of 175 Hz it depends more on the vowel being spoken and is less "
        "certain."
    ),
    "voice_quality_perception": (
        "How a clinician might rate the overall quality of your voice from 0 to 100, "
        "estimated by a model; 0 is a voice with nothing unusual to hear. It is not about "
        "gender, and it is not a diagnosis."
    ),
    "f1_median": ("The middle value of the first formant over the voiced parts of the recording."),
    "f2_median": ("The middle value of the second formant over the voiced parts of the recording."),
    "f3_median": ("The middle value of the third formant over the voiced parts of the recording."),
    "f4_median": ("The middle value of the fourth formant over the voiced parts of the recording."),
    "formant_ceiling_hz": (
        "The highest formant frequency the tracker looked for in this recording. The app "
        "chose it for you; it is not a measurement of your voice."
    ),
    "num_voiced_frames": (
        "How many analysis frames had voicing. The whole-recording formant values come from these."
    ),
    "duration_seconds": "The length of the recording in seconds.",
    "sample_rate": "The recording's sample rate in Hz.",
    "per_vowel_coverage": (
        "How many vowel segments and vowel classes the per-vowel formants rest on, with a "
        "stability score from 0 to 1; higher is steadier."
    ),
    "speaker_similarity": (
        "How alike two recordings sound to a speaker-recognition model, such as this one and "
        "a reference you enrolled. Higher means more alike; it is not a gender score."
    ),
    "resonance_f1_f3": (
        "How bright or dark your voice sounds from half the spacing between your first "
        "three formants (F1 to F3). Shown on the live gauge in Practice, on the Timeline "
        "and Compare resonance lanes and on saved-take cards; it omits F4 and can differ "
        "from a saved recording's whole-recording resonance."
    ),
    "resonance_scale": (
        "Overall vocal-tract brightness across varied connected speech, expressed as a "
        "dimensionless ratio (1.00\u00d7 is the training mean; higher is brighter, lower is "
        "darker). Withheld on sustained vowels, recordings under 3 seconds of voiced speech, "
        "or audio below 16 kHz. It is never converted to formant dispersion (Hz) or tract "
        "length (cm)."
    ),
}
