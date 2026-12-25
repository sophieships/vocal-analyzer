//! Properties the live and saved measurements must keep, with expected values worked out
//! from the arithmetic of the rule rather than read from a run.

mod vowel;

use vocal_core::levels::{
    DEFAULT_CLIPPING_THRESHOLD, DEFAULT_SILENCE_RMS, LevelMetrics, compute_level_metrics,
};
use vocal_core::resonance::{
    ResonanceConfig, StreamingResonanceAccumulator, median_resonance_estimate,
};
use vocal_core::saved::{formants, pitch, quality, vowels};
use vowel::{RATE, vowel};

/// 20 * log10(2): what halving or doubling an amplitude does to its level.
const HALVING_DB: f64 = 6.020_599_913_279_624;

fn levels(samples: &[f32]) -> LevelMetrics {
    compute_level_metrics(samples, DEFAULT_SILENCE_RMS, DEFAULT_CLIPPING_THRESHOLD).unwrap()
}

fn assert_near(actual: f64, expected: f64, tolerance: f64) {
    assert!(
        (actual - expected).abs() <= tolerance,
        "{actual} is not within {tolerance} of {expected}"
    );
}

/// 100 whole periods of a 100 Hz sine at 16 kHz.
fn sine(amplitude: f64) -> Vec<f32> {
    (0..16_000)
        .map(|i| (amplitude * libm::sin(core::f64::consts::TAU * f64::from(i) / 160.0)) as f32)
        .collect()
}

#[test]
fn a_sine_peaks_three_decibels_above_its_average_level() {
    // Peak 0.1 is -20 dBFS; a sine's RMS is its peak over sqrt(2), 10 * log10(2) lower.
    let tone = levels(&sine(0.1));
    assert_near(tone.peak_dbfs.unwrap(), -20.0, 1e-5);
    assert_near(tone.rms_dbfs.unwrap(), -20.0 - HALVING_DB / 2.0, 1e-5);
}

#[test]
fn halving_the_samples_lowers_both_live_levels_by_six_decibels() {
    let loud = sine(0.8);
    let quiet: Vec<f32> = loud.iter().map(|s| s * 0.5).collect();
    let (loud, quiet) = (levels(&loud), levels(&quiet));
    for (loud, quiet) in [
        (loud.rms_dbfs, quiet.rms_dbfs),
        (loud.peak_dbfs, quiet.peak_dbfs),
    ] {
        assert_near(quiet.unwrap() - loud.unwrap(), -HALVING_DB, 1e-9);
    }
}

#[test]
fn a_flipped_microphone_reads_the_same_live_levels() {
    // The largest swing and both clipped samples are on one side only.
    let samples = [0.2, -1.0, -1.0, 0.1, 0.3, -0.4, 0.0, 0.25];
    let metrics = levels(&samples);
    assert_eq!((metrics.peak, metrics.clipping_fraction), (1.0, 0.25));
    assert_eq!(levels(&samples.map(|s| -s)), metrics);
}

#[test]
fn one_click_does_not_turn_a_silent_packet_into_sound() {
    // One 0.005 sample in 10,000 has RMS 0.005 / 100 = 0.00005, below the 0.0001 limit.
    let mut samples = vec![0.0; 10_000];
    samples[4_321] = 0.005;
    let metrics = levels(&samples);
    assert!(metrics.is_silence && metrics.rms_dbfs.is_none());
}

#[test]
fn a_quiet_voice_above_the_silence_limit_keeps_its_level() {
    // 10^(-70 / 20) = 0.000316, above the 0.0001 (-80 dBFS) limit.
    let metrics = levels(&[0.000_316_227_77, -0.000_316_227_77]);
    assert!(!metrics.is_silence);
    assert_near(metrics.rms_dbfs.unwrap(), -70.0, 1e-5);
}

fn live(window_duration_s: f64, blocks: &[&[f64]]) -> StreamingResonanceAccumulator {
    let config = ResonanceConfig {
        window_duration_s,
        ..ResonanceConfig::default()
    };
    let mut live = StreamingResonanceAccumulator::new(RATE, config).unwrap();
    for block in blocks {
        let block: Vec<f32> = block.iter().map(|&s| s as f32).collect();
        live.add_samples(&block, DEFAULT_SILENCE_RMS).unwrap();
    }
    live
}

#[test]
fn a_sound_older_than_the_live_window_no_longer_counts() {
    let sound = vowel(8_000);
    let silence = vec![0.0; 8_000];
    let window_s = ResonanceConfig::default().window_duration_s;
    // 200 ms after the vowel the 300 ms window still holds about 100 ms of it.
    let recent = live(window_s, &[&sound, &silence[..3_200]]);
    assert!(recent.metrics().f1_median_hz.is_some());
    // 380 ms after it, every frame in the window is silent.
    let stale = live(window_s, &[&sound, &silence[..6_080]]);
    assert_eq!(stale.metrics().reasons, ["insufficient_voiced_frames"]);
    assert!(stale.frame_count() > 0 && stale.voiced_rows().is_empty());
}

#[test]
fn the_live_window_holds_the_same_frames_for_any_block_size() {
    // Frames every 20 ms: a 210 ms window holds the newest and the 10 before it, and a
    // steady vowel is voiced in each.
    let sound = vowel(12_800);
    let small: Vec<&[f64]> = sound.chunks(320).collect();
    let large: Vec<&[f64]> = sound.chunks(6_400).collect();
    let (small, large) = (live(0.21, &small), live(0.21, &large));
    assert_eq!((small.frame_count(), large.frame_count()), (11, 11));
    assert_eq!(small.voiced_rows().len(), 11);
    assert_eq!(small.voiced_rows(), large.voiced_rows());
}

#[test]
fn a_quieter_copy_has_the_same_live_formants() {
    let sound = vowel(8_000);
    let quiet: Vec<f64> = sound.iter().map(|s| s * 0.5).collect();
    let (loud, quiet) = (live(0.31, &[&sound]), live(0.31, &[&quiet]));
    assert!(loud.metrics().f1_median_hz.is_some());
    assert_eq!(quiet.metrics(), loud.metrics());
}

#[test]
fn one_bad_frame_does_not_move_the_live_resonance() {
    let mut rows = vec![[500.0, 1_500.0, 2_500.0]; 4];
    let steady = median_resonance_estimate(&rows, 5_500.0, 3);
    assert_eq!(steady.formant_dispersion_hz, Some(1_000.0));
    rows.insert(1, [1_100.0, 3_000.0, 5_000.0]);
    assert_eq!(median_resonance_estimate(&rows, 5_500.0, 3), steady);
}

#[test]
fn crossed_live_formants_are_no_reading() {
    let rows = [[500.0, 2_600.0, 2_500.0]; 3];
    let estimate = median_resonance_estimate(&rows, 5_500.0, 3);
    assert_eq!(estimate.reasons, ["insufficient_signal"]);
    assert_eq!(estimate.formant_dispersion_hz, None);
}

fn times(count: usize) -> Vec<f64> {
    (0..count).map(|i| i as f64 / 100.0).collect()
}

#[test]
fn a_pitch_glide_reads_the_same_backwards_and_an_octave_up_doubles_it() {
    // 100, 105, ... 200 Hz: each 5% of the 21 values is one 5 Hz step. The SD is
    // 5 * sqrt((21^2 - 1) / 12) = 30.28 Hz, and 30.28 / 150 = 0.202.
    let glide: Vec<f64> = (0..21).map(|i| 100.0 + 5.0 * f64::from(i)).collect();
    let up = pitch::summarize_pitch_frame_track(&glide, &times(21)).unwrap();
    assert_eq!(up[..7], [150.0, 150.0, 100.0, 200.0, 30.3, 90.0, 1.0]);
    assert_eq!(up[8..14], [105.0, 125.0, 175.0, 195.0, 50.0, 0.202]);

    let backwards: Vec<f64> = glide.iter().rev().copied().collect();
    let down = pitch::summarize_pitch_frame_track(&backwards, &times(21)).unwrap();
    assert_eq!(down[..14], up[..14]);

    let octave: Vec<f64> = glide.iter().map(|hz| hz * 2.0).collect();
    let high = pitch::summarize_pitch_frame_track(&octave, &times(21)).unwrap();
    assert_eq!(high[..4], [300.0, 300.0, 200.0, 400.0]);
    assert_eq!(high[8..13], [210.0, 250.0, 350.0, 390.0, 100.0]);
    // Voiced share, semitone SD and SD over mean are ratios.
    assert_eq!((high[6], high[7], high[13]), (up[6], up[7], up[13]));
}

#[test]
fn octave_jumps_are_six_semitones_either_side_and_keep_their_frame_numbers() {
    let hz = [0.0, 110.0, 0.0, 220.0];
    let out = pitch::summarize_pitch_frame_track(&hz, &times(4)).unwrap();
    // Two of four frames are voiced; 12 semitones apart is 6 either side of the middle.
    assert_eq!((out[6], out[7]), (0.5, 6.0));
    assert_eq!(out[14..], [1.0, 0.01, 110.0, 3.0, 0.03, 220.0]);
}

#[test]
fn repeating_a_formant_track_keeps_its_medians() {
    let track = [
        [480.0, 1_500.0, 2_500.0, 3_500.0],
        [500.0, f64::NAN, 2_480.0, 5_600.0],
        [520.0, 1_540.0, 2_520.0, 5_700.0],
    ];
    // The two F4 readings above the 5500 Hz ceiling are counted, not used.
    let once = formants::medians(&track, 5_500.0);
    let expected = [500.0, 1_520.0, 2_500.0, 3_500.0];
    assert_eq!(once[..4], expected);
    assert_eq!(once[4..], [3.0, 2.0, 3.0, 1.0, 2.0]);
    let twice = formants::medians(&[track, track].concat(), 5_500.0);
    assert_eq!(twice[..4], expected);
    assert_eq!(twice[4..], [6.0, 4.0, 6.0, 2.0, 4.0]);
}

#[test]
fn a_uniform_tube_has_the_same_spacing_whichever_formants_are_found() {
    // A tube closed at one end resonates at 500, 1500, 2500 and 3500 Hz.
    for found in [
        &[500.0, 1_500.0, 2_500.0][..],
        &[500.0, 1_500.0, 2_500.0, 3_500.0],
        &[500.0, 0.0, 2_500.0, 3_500.0],
        &[700.0, 1_700.0, 2_700.0, 3_700.0],
    ] {
        assert_eq!(formants::dispersion(found).unwrap(), 1_000.0, "{found:?}");
    }
    assert!(formants::dispersion(&[500.0, 1_500.0]).unwrap().is_nan());
}

#[test]
fn saved_clipping_does_not_depend_on_playback_level_or_polarity() {
    // Ten samples: three flat at the top, two at the bottom, so half are clipped.
    let samples = [0.1, 0.8, 0.8, 0.8, 0.1, -0.2, -0.8, -0.8, -0.2, 0.0];
    for gain in [1.0, 0.5, -1.0, -0.25] {
        let copy = samples.map(|s| s * gain);
        let clipped = quality::estimate_clipping_fraction(&copy, 16_000.0).unwrap();
        assert_eq!(clipped, 0.5, "gain {gain}");
    }
}

#[test]
fn halving_a_recording_lowers_its_noise_floor_and_keeps_its_snr() {
    // At 8 kHz: 0.5 s at amplitude 0.2, 0.5 s at 0.1, then 1 s of noise at 0.001.
    let recording: Vec<f64> = (0..16_000)
        .map(|i| {
            let amplitude = match i {
                0..4_000 => 0.2,
                4_000..8_000 => 0.1,
                _ => 0.001,
            };
            if i % 2 == 0 { amplitude } else { -amplitude }
        })
        .collect();
    let half: Vec<f64> = recording.iter().map(|s| s * 0.5).collect();
    let voiced = times(97);
    let measure = |x: &[f64]| quality::estimate_snr_and_levels(x, &voiced, 8_000.0).unwrap();
    // The voice's mean square is (0.04 + 0.01) / 2 = 0.025 and the noise's 0.000001:
    // 10 * log10(25000) = 44.0 dB. Its two levels are 6.02 dB apart.
    assert_eq!(measure(&recording), [44.0, -60.0, 6.0]);
    assert_eq!(measure(&half), [44.0, -66.0, 6.0]);
}

#[test]
fn a_vowel_is_measured_at_its_centre_in_either_direction() {
    // The first and last of five frames are left out, so 560, 500, 500 has median 500.
    // Each SD is 0.49 * 60 / 536 = 5.48% of its mean: 1 - 0.0548 / 0.15 = 0.634.
    let mut rows = [1.0, 1.0, 0.0, 0.0, 1.0].map(|edge| {
        let f1 = 500.0 + 60.0 * edge;
        [f1, 3.0 * f1, 5.0 * f1]
    });
    let expected = [500.0, 1_500.0, 2_500.0, 0.634];
    assert_eq!(vowels::stable(&rows, 5_500.0), expected);
    rows.reverse();
    assert_eq!(vowels::stable(&rows, 5_500.0), expected);
}

#[test]
fn a_wavering_vowel_is_kept_at_zero_stability() {
    // 400 and 600 Hz vary by 20% of their mean: above 15%, so no stability, but under 30%.
    let rows = [400.0, 600.0, 400.0, 600.0].map(|f1| [f1, 3.0 * f1, 5.0 * f1]);
    assert_eq!(
        vowels::stable(&rows, 5_500.0),
        [500.0, 1_500.0, 2_500.0, 0.0]
    );
}

#[test]
fn vowels_count_by_stability_times_length_at_any_speaking_rate() {
    // Weights 1.0 * 0.3, 0.8 * 0.25 and 0 * 0.5: F1 is (0.3 * 500 + 0.2 * 600) / 0.5.
    let rows = [
        [500.0, 1_500.0, 2_500.0, 1.0, 0.3],
        [600.0, 1_600.0, 2_600.0, 0.8, 0.25],
        [900.0, 1_900.0, 2_900.0, 0.0, 0.5],
    ];
    let all = vowels::aggregate(&rows);
    assert_eq!(all[0], 1.0);
    assert_near(all[1], 0.6, 1e-12);
    // Weighted mean, then the plain median, for F1, F2 and F3.
    assert_eq!(
        [all[2], all[3], all[5], all[6], all[8], all[9]],
        [540.0, 600.0, 1_540.0, 1_600.0, 2_540.0, 2_600.0]
    );
    let slow = rows.map(|[f1, f2, f3, stability, s]| [f1, f2, f3, stability, 2.0 * s]);
    assert_eq!(vowels::aggregate(&slow), all);
}
