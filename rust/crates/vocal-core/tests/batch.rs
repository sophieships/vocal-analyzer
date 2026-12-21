use core::f64::consts::TAU;
use vocal_core::{
    harmonics::harmonics, perturbation::perturbation, sibilant_batch::sibilant_batch,
};

fn tone(hz: f64, rate: usize) -> Vec<f64> {
    (0..rate / 5)
        .map(|i| libm::sin(TAU * hz * i as f64 / rate as f64))
        .collect()
}

#[test]
fn perturbation_never_pairs_across_unvoiced_gaps() {
    let mut x = tone(125.0, 16000);
    x.extend(tone(250.0, 16000).iter().map(|s| 1.3 * s));
    let mut track = [125.0; 40];
    track[19..21].fill(0.0);
    track[21..].fill(250.0);
    let p = perturbation(&x, 16000.0, &track, 0.005, 0.01);
    assert_eq!(p.jitter_local_percent, Some(0.0));
    assert_eq!(p.shimmer_local_percent, Some(0.0));
    let silent = perturbation(&[0.0; 3200], 16000.0, &track, 0.005, 0.01);
    assert_eq!(silent.jitter_local_percent, None);
    assert_eq!(silent.shimmer_local_percent, None);
}

#[test]
fn high_pitch_suppresses_only_uncorrected_results() {
    let pcm = tone(200.0, 16000);
    let measure = |hz, bw: &[f64]| harmonics(&pcm, 16000.0, hz, &[500.0, 1500.0, 3000.0], bw);
    assert!(!measure(175.0, &[]).raw_h1_h2_suppressed_at_high_f0);
    let raw = measure(200.0, &[]);
    assert!(raw.raw_h1_h2_db.is_some() && raw.raw_h1_h2_suppressed_at_high_f0);
    let partial = measure(200.0, &[60.0, 90.0]);
    assert!(!partial.raw_h1_h2_suppressed_at_high_f0);
    assert!(partial.corrected_h1_h2_db.is_some());
    assert_eq!(partial.h1_a3_db, None);
    assert_eq!(measure(4000.0, &[]).raw_h1_h2_db, None);
}

#[test]
fn wide_band_follows_the_detector_even_above_its_nyquist() {
    let pcm = tone(6000.0, 16000);
    let source = tone(9800.0, 48000);
    assert!(sibilant_batch(&pcm, &[], &source, 48000.0, &[0.0, 0.01])[0].is_none());
    let [standard, wide] = sibilant_batch(&pcm, &[], &source, 48000.0, &[]);
    assert_eq!(standard.unwrap().peak_freq_hz, 6000.0);
    let wide = wide.unwrap();
    assert_eq!(wide.frame_count, 18);
    assert_eq!(wide.peak_freq_hz, 9800.0);
    assert!(sibilant_batch(&pcm, &[], &pcm, 16000.0, &[])[1].is_none());
    let voiced: Vec<_> = (0..20).map(|i| i as f64 / 100.0).collect();
    assert!(
        sibilant_batch(&pcm, &voiced, &source, 48000.0, &[])
            .iter()
            .all(Option::is_none)
    );
}

#[test]
fn later_voiced_peak_vetoes_early_weak_candidates() {
    let mut pcm = tone(6000.0, 16000);
    pcm.iter_mut().for_each(|a| *a *= 0.001);
    pcm.extend(tone(6000.0, 16000));
    let voiced: Vec<_> = (18..40).map(|i| i as f64 / 100.0).collect();
    assert!(sibilant_batch(&pcm, &voiced, &pcm, 16000.0, &[])[0].is_none());
}

#[test]
fn sibilant_detection_needs_three_complete_frames_and_paired_window_bounds() {
    let pcm = tone(6000.0, 16000);
    let detect = |len, windows: &[f64]| {
        let [standard, _] = sibilant_batch(&pcm[..len], &[], &[], 16000.0, windows);
        standard.map(|band| band.frame_count)
    };
    // One 400-sample frame and two 160-sample hops just cover a 45 ms segment.
    assert_eq!(detect(720, &[0.0, 0.1]), Some(3));
    assert_eq!(detect(719, &[]), None);
    assert_eq!(detect(720, &[0.0, 0.1, 0.2]), None);
}

#[test]
fn rejected_first_block_clears_an_unfinished_recording() {
    let pcm = tone(6000.0, 16000);
    let source = tone(9800.0, 48000);
    let mut detector = vocal_core::sibilant_batch::Detector::default();
    detector.block([&pcm, &[], &source, &[]], 48000.0, 0, 4800);
    detector.block([&pcm, &[], &source, &[]], f64::NAN, 0, 4800);
    let bands = detector.block([&pcm, &[], &source[4800..], &[]], 48000.0, 4800, 0);
    assert!(bands.iter().all(Option::is_none));
}
