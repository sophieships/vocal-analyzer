use super::*;

fn tone(amplitude: f64, freq_hz: f64, rate: u32, duration_s: f64) -> Vec<f64> {
    let n = (f64::from(rate) * duration_s) as usize;
    (0..n)
        .map(|i| {
            let t = (i as f64) / f64::from(rate);
            amplitude * libm::sin(2.0 * core::f64::consts::PI * freq_hz * t)
        })
        .collect()
}

fn sine_wave(freq_hz: f64, rate: u32, duration_s: f64) -> Vec<f64> {
    tone(0.5, freq_hz, rate, duration_s)
}

fn track(samples: &[f64], gain: f64) -> Vec<ProbPitchFrame> {
    let scaled = samples.iter().map(|sample| gain * sample).collect();
    track_pitch_viterbi(scaled, 16000, &ProbPitchConfig::default()).unwrap()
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

/// A voice followed by a low hum and a faint voice, which sit just above the rumble and
/// silence gates at this level and would fall below fixed ones 12 dB down.
fn voice_with_quiet_tail() -> Vec<f64> {
    let mut audio = tone(0.2, 180.0, 16000, 0.5);
    audio.extend(tone(0.01, 65.0, 16000, 0.4));
    audio.extend(tone(0.0003, 180.0, 16000, 0.4));
    audio
}

#[test]
fn recording_gain_does_not_change_the_offline_track() {
    let audio = voice_with_quiet_tail();
    let original = track(&audio, 1.0);
    let hum = original.iter().filter(|f| (0.55..0.85).contains(&f.time_s));
    assert!(hum.clone().count() > 20);
    for frame in hum {
        let f0 = frame.f0_hz.expect("the quiet hum is voiced");
        assert!((f0 - 65.0).abs() < 1.0, "got {f0}");
    }
    assert!(original.last().unwrap().voiced);

    // A power of two scales every sample exactly, so those tracks must match bit for bit.
    let exact = track(&audio, 0.25);
    let rounded = track(&audio, 0.251);
    assert_eq!(
        (exact.len(), rounded.len()),
        (original.len(), original.len())
    );
    for ((a, b), frame) in exact.iter().zip(&rounded).zip(&original) {
        assert_eq!(a, frame);
        assert_eq!(b.voiced, frame.voiced, "at {} s", frame.time_s);
    }
}

#[test]
fn silence_and_faint_hum_stay_unvoiced() {
    for amplitude in [0.0, 1e-4] {
        let frames = track(&tone(amplitude, 180.0, 16000, 0.4), 1.0);
        assert!(!frames.is_empty());
        assert!(frames.iter().all(|frame| !frame.voiced));
    }
}

#[test]
fn one_click_does_not_hide_a_quiet_voice() {
    // Gates that followed the sample peak would rise above this voice.
    let mut audio = tone(0.0005, 180.0, 16000, 0.6);
    audio[800] = 1.0;
    let frames = track(&audio, 1.0);
    let voice = frames.iter().filter(|frame| frame.time_s > 0.15);
    assert!(voice.clone().count() > 35);
    for frame in voice {
        assert!(frame.voiced, "at {} s", frame.time_s);
    }
}
