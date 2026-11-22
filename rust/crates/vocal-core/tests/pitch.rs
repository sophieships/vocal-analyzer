use core::f64::consts::PI;

use vocal_core::InvalidArgument;
use vocal_core::pitch::{
    PITCH_PREVIEW_SOURCE, PitchOptions, estimate_f0, frame_periodicity_at,
    has_lower_octave_spectral_support,
};

const RATE: u32 = 16_000;

/// `amplitude * sin(2 pi k f t)` summed over `(k, amplitude)` partials, 80 ms at 16 kHz.
fn harmonics(f0_hz: f64, partials: &[(f64, f64)], length: usize) -> Vec<f64> {
    (0..length)
        .map(|index| {
            let t = index as f64 / f64::from(RATE);
            partials
                .iter()
                .map(|&(k, amplitude)| amplitude * libm::sin(2.0 * PI * k * f0_hz * t))
                .sum()
        })
        .collect()
}

fn sine(f0_hz: f64) -> Vec<f64> {
    harmonics(f0_hz, &[(1.0, 0.5)], 1280)
}

#[test]
fn a_sine_reads_voiced_at_its_frequency() {
    let estimate = estimate_f0(&sine(220.0), RATE, &PitchOptions::default()).unwrap();
    assert!(estimate.voiced && estimate.confidence > 0.9);
    assert!((estimate.f0_hz.unwrap() - 220.0).abs() < 1.0);
    assert_eq!(estimate.window_duration_s, 0.08);
    assert_eq!(estimate.source, PITCH_PREVIEW_SOURCE);
    assert!(!estimate.prior_override);
}

#[test]
fn published_f0_has_two_decimals() {
    let f0 = estimate_f0(&sine(187.3), RATE, &PitchOptions::default())
        .unwrap()
        .f0_hz
        .unwrap();
    assert_eq!((f0 * 100.0).round() / 100.0, f0);
}

#[test]
fn silence_and_short_input_are_unvoiced_with_zero_confidence() {
    for samples in [vec![0.0; 1280], vec![0.5, -0.5]] {
        let estimate = estimate_f0(&samples, RATE, &PitchOptions::default()).unwrap();
        assert_eq!(
            (estimate.f0_hz, estimate.confidence, estimate.voiced),
            (None, 0.0, false)
        );
    }
}

#[test]
fn the_level_gate_rejects_a_quiet_sine() {
    let options = PitchOptions {
        min_rms: 0.5,
        ..PitchOptions::default()
    };
    let estimate = estimate_f0(&sine(220.0), RATE, &options).unwrap();
    assert!(!estimate.voiced && estimate.confidence == 0.0);
}

#[test]
fn a_voice_above_the_ceiling_is_rejected_instead_of_reported_at_a_submultiple() {
    let options = PitchOptions {
        pitch_ceiling_hz: 300.0,
        ..PitchOptions::default()
    };
    assert!(!estimate_f0(&sine(700.0), RATE, &options).unwrap().voiced);
}

#[test]
fn the_prior_keeps_the_lower_octave_when_its_peak_nearly_ties() {
    // A dominant second harmonic: the global maximum sits at the 220 Hz period, and the
    // 110 Hz period still peaks almost as high.
    let samples = harmonics(110.0, &[(1.0, 0.1), (2.0, 0.6)], 1280);
    let free = estimate_f0(&samples, RATE, &PitchOptions::default()).unwrap();
    assert!((free.f0_hz.unwrap() - 220.0).abs() < 2.0);
    let options = PitchOptions {
        previous_f0_hz: Some(110.0),
        ..PitchOptions::default()
    };
    let held = estimate_f0(&samples, RATE, &options).unwrap();
    assert!((held.f0_hz.unwrap() - 110.0).abs() < 2.0);
    assert!(held.prior_override);
}

#[test]
fn a_prior_far_from_any_peak_stands_down() {
    let options = PitchOptions {
        previous_f0_hz: Some(370.0),
        ..PitchOptions::default()
    };
    let estimate = estimate_f0(&sine(150.0), RATE, &options).unwrap();
    assert!((estimate.f0_hz.unwrap() - 150.0).abs() < 1.0);
    assert!(!estimate.prior_override);
}

#[test]
fn invalid_arguments_raise_the_reference_messages() {
    let samples = sine(220.0);
    let with = |options: PitchOptions| estimate_f0(&samples, RATE, &options).unwrap_err();
    let defaults = PitchOptions::default();
    assert_eq!(
        estimate_f0(&samples, 0, &defaults).unwrap_err(),
        InvalidArgument("sample_rate_hz must be positive")
    );
    assert_eq!(
        with(PitchOptions {
            pitch_floor_hz: f64::NAN,
            ..defaults
        }),
        InvalidArgument("pitch_floor_hz must be finite")
    );
    assert_eq!(
        with(PitchOptions {
            pitch_floor_hz: 700.0,
            ..defaults
        }),
        InvalidArgument("pitch_floor_hz must be lower than pitch_ceiling_hz")
    );
    assert_eq!(
        with(PitchOptions {
            min_confidence: 1.5,
            ..defaults
        }),
        InvalidArgument("min_confidence must be between 0 and 1")
    );
    assert_eq!(
        with(PitchOptions {
            min_rms: -1.0,
            ..defaults
        }),
        InvalidArgument("min_rms must be non-negative")
    );
    assert_eq!(
        estimate_f0(&[0.1, f64::INFINITY, 0.2], RATE, &defaults).unwrap_err(),
        InvalidArgument("samples must be finite")
    );
}

#[test]
fn frame_periodicity_is_one_for_a_sine_at_its_period_and_zero_past_the_frame() {
    // 200 Hz at 16 kHz is a whole 80-sample period, so the lagged frame repeats exactly.
    let frame = harmonics(200.0, &[(1.0, 0.5)], 400);
    assert!((frame_periodicity_at(&frame, RATE, 200.0).unwrap() - 1.0).abs() < 1e-12);
    // Half a period later the frame is its own negative.
    assert!((frame_periodicity_at(&frame, RATE, 400.0).unwrap() + 1.0).abs() < 1e-12);
    assert_eq!(frame_periodicity_at(&frame, RATE, 30.0).unwrap(), 0.0);
    assert_eq!(frame_periodicity_at(&[0.0; 400], RATE, 200.0).unwrap(), 0.0);
    assert!(frame_periodicity_at(&frame, RATE, 0.0).is_err());
}

#[test]
fn odd_harmonics_support_the_lower_octave_and_a_pure_upper_note_does_not() {
    let dominant_second = harmonics(110.0, &[(1.0, 0.2), (2.0, 0.6), (3.0, 0.1)], 1280);
    assert!(has_lower_octave_spectral_support(
        &dominant_second,
        RATE,
        110.0
    ));
    let upper_note = sine(220.0);
    assert!(!has_lower_octave_spectral_support(&upper_note, RATE, 110.0));
    assert!(!has_lower_octave_spectral_support(
        &[0.0; 1280],
        RATE,
        110.0
    ));
    assert!(!has_lower_octave_spectral_support(&[0.1, 0.2], RATE, 110.0));
}

#[test]
fn the_lower_octave_band_half_width_is_one_and_a_half_bins_computed_as_rate_over_length() {
    // At 10,624 Hz and 850 samples, bins 7 and 10 sit 18.748235... Hz from 106.24 Hz,
    // level with 1.5 bins. 1.5 * (rate / n) is 18.748235294117645 and keeps them out;
    // (1.5 * rate) / n is 18.74823529411765 and takes them in. The samples are the
    // float32 window of the reference test deleted in #1539, bit for bit, and the
    // deleted Python reference returned False on them.
    let rate = 10_624.0;
    let window: Vec<f64> = (0..850)
        .map(|index| {
            let t = index as f64 / rate;
            let sample = 0.01583 * libm::sin(2.0 * PI * 106.113 * t)
                + 0.5 * libm::sin(4.0 * PI * 106.113 * t);
            f64::from(sample as f32)
        })
        .collect();
    assert!(!has_lower_octave_spectral_support(&window, 10_624, 106.24));
}
