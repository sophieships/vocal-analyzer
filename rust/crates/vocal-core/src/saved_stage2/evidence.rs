//! Use the same condition flags for recording warnings and ordered evidence reasons.
use super::*;

fn record(level: &str, reasons: Vec<Json>) -> Json {
    object([("confidence", text(level)), ("reasons", Array(reasons))])
}

pub(super) fn unavailable(reason: &str) -> Json {
    record("unavailable", vec![text(reason)])
}

const RATE: &str = "sample_rate_below_16khz";

pub(super) fn build(action: &str, d: &Json) -> Json {
    if action == "harmonicity" {
        return if d.number("mean_hnr_db").is_some() {
            record("high", vec![])
        } else {
            unavailable("no_valid_harmonicity_frames")
        };
    }
    let low = d.value("sample_rate_hz") < 16000.;
    let has = d.flag("has_voice_quality");
    let skip = d.field("voice_quality_skip_reason");
    let mut warnings = vec![];
    if action == "failures" {
        if !low && !has {
            if skip.string() == "harmonics_above_nyquist" {
                warnings.push(text("Harmonic voice-quality measures were not taken: twice the median pitch is above the highest frequency the analysis keeps."));
            } else if skip == &Null {
                warnings.push(text(
                    "Harmonic voice-quality extraction was unsuccessful for this recording.",
                ));
            }
        }
        if !d.flag("intensity_measured") {
            warnings.push(text(
                "Intensity measurement was unsuccessful for this recording.",
            ));
        }
        return Array(warnings);
    }
    if action == "channel" {
        if low || !d.number("bandwidth").is_some_and(|x| x <= 4000.) {
            return Null;
        }
        let update = |key| {
            let old = d.field(key);
            let mut reasons = old.field("reasons").items().to_vec();
            reasons.push(text("low_effective_bandwidth"));
            record(
                if old.field("confidence").string() == "unavailable" {
                    "unavailable"
                } else {
                    "low"
                },
                reasons,
            )
        };
        return object([
            ("resonance", update("resonance")),
            ("resonance_scale", update("resonance_scale")),
        ]);
    }
    let pitch = d.value("pitch_median_hz");
    let f1 = d.value("f1_median_hz");
    let coupling = f1 > 0. && pitch > 0.8 * f1;
    let snr = d.value("estimated_snr_db");
    let clip = d.value("clipping_fraction");
    let noisy = snr < LOW_SNR;
    let clipped = clip >= CLIPPING;
    if action == "warnings" {
        if low {
            warnings.push(text("Sample rate is below 16 kHz, so resonance, voice quality H1* and sibilants were not measured: the recording lacks the high frequencies they need."));
        } else if pitch > 200. {
            warnings.push(text("High pitch makes formant tracking less accurate (median pitch above 200 Hz), so read resonance numbers with caution."));
        }
        if pitch > 175. && has {
            warnings.push(text("With a median pitch above 175 Hz, voice-quality measures depend more on the vowel being spoken and are less certain."));
        }
        if !low && coupling {
            warnings.push(text("F0 is close to F1, which increases source-filter coupling and can bias formant and voice-quality measurements."));
        }
        if noisy {
            warnings.push(Str(format!("Recording appears noisy (signal-to-noise ratio about {snr:.0} dB). Pitch is the most reliable number here. Read resonance with caution; voice-quality numbers, including HNR, are the most likely to be off.")));
        }
        if clipped {
            warnings.push(Str(format!("Recording appears clipped ({:.1}% of samples at the maximum level). Pitch may still be usable; read resonance and voice-quality numbers, including HNR, with caution.", clip * 100.)));
        }
        return Array(warnings);
    }
    let signal = [(noisy, "low_snr"), (clipped, "clipping_detected")];
    let reasons = |flags: &[(bool, &str)]| {
        flags
            .iter()
            .filter(|p| p.0)
            .map(|p| text(p.1))
            .collect::<Vec<_>>()
    };
    // Only the two signal warnings apply to pitch, so it stays measurable
    // even when resonance has too many caveats to report.
    let graded = |r: Vec<Json>| {
        let confidence = match r.len() {
            0 => "high",
            1 => "moderate",
            2 => "low",
            _ => "unavailable",
        };
        record(confidence, r)
    };
    let pitch_reasons = reasons(&signal);
    let resonance = if low {
        unavailable(RATE)
    } else if !d.flag("has_formant_dispersion") {
        unavailable("insufficient_usable_formants")
    } else {
        let mut r = reasons(&[
            (pitch > 200., "high_f0_burg_instability"),
            (coupling, "source_filter_coupling"),
        ]);
        r.extend_from_slice(&pitch_reasons);
        graded(r)
    };
    let (level, mut voice) = if low {
        ("unavailable", vec![text(RATE)])
    } else if !has {
        (
            "unavailable",
            vec![if skip == &Null {
                text("voice_quality_extraction_failed")
            } else {
                skip.clone()
            }],
        )
    } else {
        let mut r = reasons(&[
            (pitch > 175., "high_f0_suppression"),
            signal[0],
            signal[1],
            (
                d.flag("voice_quality_correction_failed"),
                "correction_failed",
            ),
        ]);
        let level = if r.is_empty() { "high" } else { "low" };
        // Missing complementary measures do not lower confidence in the harmonics.
        for key in ["ltas_unavailable", "perturbation_unavailable"] {
            if d.flag(&format!("voice_quality_{key}")) {
                r.push(text(key));
            }
        }
        (level, r)
    };
    let quality = record(level, voice.clone());
    let coherence = if d.field("coherence") == &Null {
        // Measured voice quality already includes the signal warnings.
        if level == "unavailable" {
            voice.extend_from_slice(&pitch_reasons);
        }
        voice.insert(0, text("insufficient_data"));
        record("unavailable", voice)
    } else {
        quality.clone()
    };
    // Speaker similarity is descriptive and cannot verify identity. Sibilants
    // need word or phone agreement with the energy detector to earn high confidence.
    let speaker = d.field("speaker_similarity_reason").string();
    let similarity = if d.flag("has_speaker_similarity") {
        record("moderate", vec![text("descriptive_cue")])
    } else {
        unavailable(if speaker.is_empty() {
            "speaker_similarity_disabled"
        } else {
            speaker
        })
    };
    let method = d.field("sibilant_method").string();
    let gated = method == "word_gated";
    let gate = d.field("sibilant_word_gated_reason").string();
    let sibilants = match (method, low, gate) {
        ("off", _, _) => unavailable("sibilant_analysis_disabled"),
        (_, true, _) => unavailable(RATE),
        ("word_gated", _, "transcript_unavailable" | "no_sibilant_frames_in_phones") => {
            unavailable(gate)
        }
        ("word_gated", _, "no_sibilant_words") => unavailable("no_sibilant_words_in_transcript"),
        ("word_gated", _, "no_frames_detected") => unavailable("no_sibilant_frames_in_words"),
        ("word_gated", _, "no_sibilant_phones") => unavailable("no_sibilant_phones_in_alignment"),
        _ if !d.flag("has_sibilants") => unavailable("no_sibilant_detected"),
        _ => {
            let detector = if !gated {
                "heuristic_detector"
            } else if d.field("sibilant_result_method").string() == "phone_gated" {
                "phone_gated"
            } else {
                method
            };
            let r = reasons(&[
                (true, detector),
                signal[0],
                signal[1],
                (
                    d.value("sibilant_segment_count") < 3.,
                    "sibilant_low_coverage",
                ),
            ]);
            record(
                if r.len() > 1 {
                    "low"
                } else if gated {
                    "high"
                } else {
                    "moderate"
                },
                r,
            )
        }
    };
    object([
        ("pitch", graded(pitch_reasons)),
        ("resonance", resonance),
        ("voice_quality", quality),
        ("f0_tilt_coherence", coherence),
        ("sibilants", sibilants),
        ("speaker_similarity", similarity),
    ])
}
