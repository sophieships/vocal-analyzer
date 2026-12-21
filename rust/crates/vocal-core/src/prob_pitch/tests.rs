use super::*;

fn sine_wave(freq_hz: f64, rate: u32, duration_s: f64) -> Vec<f64> {
    let n = (f64::from(rate) * duration_s) as usize;
    (0..n)
        .map(|i| {
            let t = (i as f64) / f64::from(rate);
            0.5 * libm::sin(2.0 * core::f64::consts::PI * freq_hz * t)
        })
        .collect()
}

#[test]
fn sub_floor_drift_does_not_produce_a_voiced_pitch() {
    let audio = sine_wave(20.0, 16000, 0.3);
    let frames = track_pitch_viterbi(audio, 16000, &ProbPitchConfig::default()).unwrap();
    assert!(!frames.is_empty());
    assert!(frames.iter().all(|frame| !frame.voiced));
}

#[test]
fn tracks_high_pitch_without_octave_drop() {
    let audio = sine_wave(440.0, 16000, 0.3);
    let frames = track_pitch_viterbi(audio, 16000, &ProbPitchConfig::default()).unwrap();
    assert!(!frames.is_empty());
    for frame in &frames {
        let f0 = frame.f0_hz.expect("voiced");
        assert!((f0 - 440.0).abs() < 2.0, "got {f0}");
    }
}

#[test]
fn unrepresentable_pitch_windows_are_rejected() {
    for cfg in [
        ProbPitchConfig {
            pitch_floor_hz: f64::MIN_POSITIVE,
            ..ProbPitchConfig::default()
        },
        ProbPitchConfig {
            window_s: f64::MAX,
            ..ProbPitchConfig::default()
        },
    ] {
        assert!(track_pitch_viterbi(Vec::new(), 16000, &cfg).is_err());
    }
}
