//! Sound that is not a voice must not get a confident reading, and a real voice must keep
//! its pitch through an offset, a level change and clipping.

use core::f64::consts::{PI, TAU};

use vocal_core::analyzer::StreamingAnalyzer;
use vocal_core::config::AnalyzerConfig;
use vocal_core::cpps::extract_cpps;
use vocal_core::packet::Packet;
use vocal_core::prob_pitch::{ProbPitchConfig, ProbPitchFrame, track_pitch_viterbi};

use crate::signals::{
    Rng, clip, narrow, noise, offset, samples_in, scale_to_peak, tone, voice as steady_voice,
};

const RATE: u32 = 16_000;
/// A packet reports the pitch of a moment 125 ms before its end, and the center it reports
/// can be half a 50 ms window past the last voiced sample.
const PITCH_LAG_S: f64 = 0.150;
const HALF_PITCH_WINDOW_S: f64 = 0.025;
/// The live resonance median covers 300 ms of 30 ms frames.
const RESONANCE_LAG_S: f64 = 0.330;

fn live(signal: &[f64]) -> Vec<Packet> {
    live_with(r#""pitch", "resonance", "resonance_scale""#, signal)
}

fn live_with(metrics: &str, signal: &[f64]) -> Vec<Packet> {
    let config = AnalyzerConfig::from_json(&format!(
        r#"{{"schema_version": "realtime-config-v1", "enabled_metrics": ["levels", {metrics}]}}"#
    ))
    .unwrap();
    let mut analyzer = StreamingAnalyzer::new(config).unwrap();
    let mut packets = Vec::new();
    for (index, chunk) in narrow(signal).chunks(320).enumerate() {
        packets.extend(
            analyzer
                .accept_samples(chunk, RATE, index as f64 * 0.02, &mut || 0.0)
                .unwrap(),
        );
    }
    packets
}

fn saved(signal: &[f64]) -> Vec<ProbPitchFrame> {
    track_pitch_viterbi(signal.to_vec(), RATE, &ProbPitchConfig::default()).unwrap()
}

/// The dispersion shown for F1 to F3, if any.
fn resonance(packet: &Packet) -> Option<f64> {
    packet.resonance.as_ref()?.formant_dispersion_hz
}

fn scale(packet: &Packet) -> Option<f64> {
    packet.resonance_scale.as_ref()?.scale
}

fn assert_no_pitch(name: &str, signal: &[f64]) {
    for packet in live_with(r#""pitch", "rolling_pitch""#, signal) {
        let at = packet.timestamp_s;
        assert!(!packet.frame.voiced, "{name}: live voiced at {at}");
        assert_eq!(packet.frame.f0_hz, None, "{name}: live pitch at {at}");
        assert_eq!(packet.frame.confidence, "unavailable", "{name} at {at}");
        let rolling = packet.rolling.as_ref().unwrap();
        assert_eq!(rolling.median_f0_hz, None, "{name}: rolling at {at}");
    }
    let voiced = saved(signal).iter().filter(|frame| frame.voiced).count();
    assert_eq!(voiced, 0, "{name}: saved voiced frames");
}

fn sum(left: &[f64], right: &[f64]) -> Vec<f64> {
    left.iter().zip(right).map(|(a, b)| a + b).collect()
}

/// Mains hum: ten harmonics, each weaker than the one below it.
fn hum(hz: f64, amplitude: f64, seconds: f64) -> Vec<f64> {
    (2..=10).fold(tone(hz, amplitude, seconds, RATE), |total, k| {
        let k = f64::from(k);
        sum(&total, &tone(k * hz, amplitude / k, seconds, RATE))
    })
}

/// Noise that falls 6 dB per octave.
fn brown(seed: u64, peak: f64, seconds: f64) -> Vec<f64> {
    let mut level = 0.0;
    let mut signal = noise(seed, 1.0, seconds, RATE);
    for sample in &mut signal {
        level = 0.998 * level + *sample;
        *sample = level;
    }
    scale_to_peak(&mut signal, peak);
    signal
}

/// Noise that falls about 3 dB per octave: a sum of three one-pole filters.
fn pink(seed: u64, peak: f64, seconds: f64) -> Vec<f64> {
    let mut poles = [
        (0.0, 0.997_65, 0.099),
        (0.0, 0.963, 0.297),
        (0.0, 0.57, 1.053),
    ];
    let mut signal = noise(seed, 1.0, seconds, RATE);
    for sample in &mut signal {
        let white = *sample;
        *sample = 0.185 * white;
        for (state, pole, gain) in &mut poles {
            *state = *pole * *state + *gain * white;
            *sample += *state;
        }
    }
    scale_to_peak(&mut signal, peak);
    signal
}

/// Noise through one resonance, like the hum of a fan.
fn narrow_band(seed: u64, hz: f64, bandwidth_hz: f64, seconds: f64) -> Vec<f64> {
    let radius = libm::exp(-PI * bandwidth_hz / f64::from(RATE));
    let a1 = 2.0 * radius * libm::cos(TAU * hz / f64::from(RATE));
    let (mut y1, mut y2) = (0.0, 0.0);
    let mut signal = noise(seed, 1.0, seconds, RATE);
    for sample in &mut signal {
        let y = *sample + a1 * y1 - radius * radius * y2;
        (y2, y1) = (y1, y);
        *sample = y;
    }
    scale_to_peak(&mut signal, 0.3);
    signal
}

fn clicks(seed: u64, per_second: f64, seconds: f64) -> Vec<f64> {
    let mut rng = Rng::new(seed);
    (0..samples_in(seconds, RATE))
        .map(|_| f64::from(u8::from(rng.unit() < per_second / f64::from(RATE))) * 0.8)
        .collect()
}

fn whistle_glide(low_hz: f64, high_hz: f64, seconds: f64) -> Vec<f64> {
    let count = samples_in(seconds, RATE);
    let mut phase = 0.0;
    (0..count)
        .map(|n| {
            let hz = low_hz * libm::pow(high_hz / low_hz, n as f64 / count as f64);
            phase += TAU * hz / f64::from(RATE);
            0.3 * libm::sin(phase)
        })
        .collect()
}

#[test]
fn silence_dither_offsets_steps_and_a_click_have_no_reading() {
    let count = samples_in(0.8, RATE);
    let mut step = vec![0.0; count];
    step[count / 2..].fill(0.5);
    let mut click = vec![0.0; count];
    click[count / 2] = 1.0;
    for (name, signal) in [
        ("silence", vec![0.0; count]),
        ("dither", noise(1, 1.0 / 32_768.0, 0.8, RATE)),
        ("full scale offset", vec![1.0; count]),
        ("small offset", vec![0.01; count]),
        ("step", step),
        ("click", click),
    ] {
        assert_no_pitch(name, &signal);
        for packet in live_with(r#""quality", "resonance""#, &signal) {
            assert_eq!(resonance(&packet), None, "{name}");
            assert_eq!(packet.quality.unwrap().periodicity, None, "{name}");
        }
    }
}

#[test]
fn broadband_noise_and_random_clicks_have_no_pitch() {
    for seed in 1..=2 {
        assert_no_pitch("quiet white", &noise(seed, 0.01, 0.6, RATE));
        assert_no_pitch("white", &noise(seed, 0.5, 0.6, RATE));
        assert_no_pitch("pink", &pink(seed, 0.5, 0.6));
        assert_no_pitch("brown", &brown(seed, 0.5, 0.6));
        assert_no_pitch("sparse clicks", &clicks(seed, 5.0, 0.6));
        assert_no_pitch("dense clicks", &clicks(seed, 100.0, 0.6));
    }
}

/// 50 Hz is below both pitch ranges. 60 Hz is the lowest pitch of a saved take, so only
/// the live range, which starts at 75 Hz, has to leave it out.
#[test]
fn mains_hum_below_the_floor_has_no_pitch() {
    for amplitude in [0.01, 0.3] {
        assert_no_pitch("50 Hz hum", &hum(50.0, amplitude, 0.6));
        for packet in live_with(r#""pitch""#, &hum(60.0, amplitude, 0.6)) {
            assert_eq!(packet.frame.f0_hz, None);
        }
    }
}

/// 1.8 s is past the 1.5 s the live scale waits for, so only the shape of the sound
/// withholds it.
#[test]
fn a_hum_and_a_beep_have_no_resonance_scale() {
    for signal in [hum(100.0, 0.3, 1.8), tone(440.0, 0.3, 1.8, RATE)] {
        let packets = live_with(r#""resonance_scale""#, &signal);
        assert_eq!(packets.iter().find_map(scale), None);
        let last = packets.last().unwrap().resonance_scale.as_ref().unwrap();
        assert_eq!(last.reasons, ["too_little_sound_variety"]);
    }
}

#[test]
fn tones_inside_and_at_the_live_limits_read_their_own_pitch() {
    for hz in [75.0, 76.0, 200.0, 440.0, 590.0, 600.0] {
        let packets = live_with(r#""pitch""#, &tone(hz, 0.5, 0.3, RATE));
        let f0 = packets.last().unwrap().frame.f0_hz.unwrap();
        assert!((f0 / hz - 1.0).abs() < 0.01, "{hz} Hz read {f0}");
    }
}

/// The live level gate takes the first 50 ms as the room, so the take opens with some.
#[test]
fn a_voice_keeps_its_pitch_through_offset_level_and_clipping() {
    for hz in [120.0, 200.0, 350.0] {
        let room = noise(1, 0.0005, 0.1, RATE);
        let voice = [room, steady_voice(hz, 0.5, 0.3, RATE)].concat();
        let quiet: Vec<f64> = voice.iter().map(|sample| 0.1 * sample).collect();
        for (name, signal) in [
            ("offset", offset(&voice, 0.1)),
            ("quiet", quiet.clone()),
            ("quiet with offset", offset(&quiet, 0.1)),
            ("clipped by 6 dB", clip(&voice, 4.0)),
        ] {
            let near = |f0: Option<f64>| f0.is_some_and(|f0| (f0 / hz - 1.0).abs() < 0.01);
            let packets = live_with(r#""pitch""#, &signal);
            for packet in packets.iter().filter(|p| p.frame.timestamp_s > 0.15) {
                assert!(near(packet.frame.f0_hz), "{name} {hz}: live {packet:?}");
            }
            for frame in saved(&signal).iter().filter(|f| f.time_s > 0.15) {
                assert!(near(frame.f0_hz), "{name} {hz}: saved {frame:?}");
            }
        }
    }
}

#[test]
fn a_voice_reading_ends_with_the_voice() {
    let voice = steady_voice(220.0, 0.6, 0.6, RATE);
    let count = samples_in(0.6, RATE);
    for (name, rest) in [
        ("silence", vec![0.0; count]),
        ("offset", vec![0.3; count]),
        ("white noise", noise(4, 0.3, 0.6, RATE)),
        ("50 Hz hum", hum(50.0, 0.03, 0.6)),
    ] {
        let signal = [voice.clone(), rest].concat();
        for packet in live_with(r#""pitch", "resonance""#, &signal) {
            let (at, center) = (packet.timestamp_s - 0.6, packet.frame.timestamp_s - 0.6);
            if packet.frame.voiced {
                assert!(center <= HALF_PITCH_WINDOW_S, "{name}: center {center}");
                assert!(at <= PITCH_LAG_S, "{name}: voiced {at} s after the voice");
            }
            if resonance(&packet).is_some() {
                assert!(at <= RESONANCE_LAG_S, "{name}: resonance {at} s after");
            }
        }
    }
}

#[test]
#[ignore = "known failure: a live tone above the ceiling reads as a third or fifth of itself"]
fn a_live_tone_above_the_ceiling_has_no_pitch() {
    let packets = live(&tone(1_000.0, 0.5, 0.2, RATE));
    assert_eq!(packets.last().unwrap().frame.f0_hz, None);
}

#[test]
#[ignore = "known failure: a saved tone above the ceiling reads as a third or fifth of itself"]
fn a_saved_tone_above_the_ceiling_has_no_pitch() {
    let frames = saved(&tone(1_000.0, 0.5, 0.05, RATE));
    assert_eq!(frames[0].f0_hz, None);
}

/// Either no pitch or the true one is right. The limit itself is neither.
#[test]
#[ignore = "known failure: a tone just outside the range reads as the limit it passed"]
fn a_tone_just_outside_the_range_does_not_read_as_the_limit() {
    for hz in [65.0, 625.0] {
        let packets = live(&tone(hz, 0.5, 0.3, RATE));
        if let Some(f0) = packets.last().unwrap().frame.f0_hz {
            assert!((f0 / hz - 1.0).abs() < 0.01, "{hz} Hz read {f0}");
        }
    }
}

/// One sine holds no resonances, so three formants fitted to it describe the window.
#[test]
#[ignore = "known failure: three formants are fitted to a single sine"]
fn a_pure_tone_has_no_formants() {
    let packets = live(&tone(200.0, 0.5, 0.3, RATE));
    assert_eq!(packets.iter().find_map(resonance), None);
}

#[test]
#[ignore = "known failure: a gliding whistle gets a resonance scale with high confidence"]
fn a_gliding_whistle_has_no_resonance_scale() {
    let packets = live(&whistle_glide(500.0, 4_000.0, 4.0));
    assert_eq!(packets.iter().find_map(scale), None);
}

/// Noise 30 Hz wide around 120 Hz correlates with itself one period later by 0.46 on
/// average, below the 0.50 that voicing needs and far below the 0.70 that reads as high.
#[test]
#[ignore = "known failure: fan noise reads as a pitch with high confidence in some frames"]
fn fan_noise_is_rarely_a_confident_pitch() {
    let packets: Vec<Packet> = (1..=5)
        .flat_map(|seed| live_with(r#""pitch""#, &narrow_band(seed, 120.0, 30.0, 4.0)))
        .collect();
    let high = |packet: &&Packet| packet.frame.confidence == "high";
    let share = packets.iter().filter(high).count() as f64 / packets.len() as f64;
    assert!(share < 0.05, "{share}");
}

/// The hum peaks near -60 dBFS, under the -50 dBFS a live frame must clear.
#[test]
#[ignore = "known failure: the live level gate counts a constant offset as loudness"]
fn an_offset_does_not_lift_a_faint_hum_over_the_level_gate() {
    let packets = live(&offset(&hum(100.0, 0.0005, 0.3), 0.04));
    assert_eq!(packets.last().unwrap().frame.f0_hz, None);
}

#[test]
#[ignore = "known failure: a constant offset has a cepstral peak"]
fn a_constant_offset_has_no_cepstral_peak() {
    assert_eq!(extract_cpps(vec![0.01; samples_in(0.5, RATE)], RATE), None);
}

/// Singers and children reach these notes. No pitch or the true one is right; a confident
/// note more than an octave too low is not.
#[test]
#[ignore = "known failure: a voice above the ceiling reads as a third or fifth of itself"]
fn a_voice_above_the_ceiling_does_not_read_as_a_low_one() {
    let sung = steady_voice(784.0, 0.5, 0.3, RATE);
    let live = live_with(r#""pitch""#, &sung).pop().unwrap().frame.f0_hz;
    let tracked = saved(&sung).pop().unwrap().f0_hz;
    for f0 in [live, tracked].into_iter().flatten() {
        assert!((f0 / 784.0 - 1.0).abs() < 0.01, "784 Hz read {f0}");
    }
}

#[test]
fn the_scale_hears_each_sound_once() {
    let packets = live_with(r#""resonance_scale""#, &steady_voice(140.0, 0.4, 0.6, RATE));
    let last = packets.last().unwrap().resonance_scale.as_ref().unwrap();
    assert!(last.voiced_s > 0.3 && last.voiced_s <= 0.6, "{last:?}");
}

/// The level gate learns the room from the first sound, also when a microphone opens with
/// digital silence.
#[test]
fn a_steady_room_hum_is_not_a_voice() {
    for silence_s in [0.0, 0.1] {
        let silence = vec![0.0; samples_in(silence_s, RATE)];
        let room = [silence, tone(100.0, 0.02, 0.6, RATE)].concat();
        for packet in live_with(r#""pitch""#, &room) {
            assert_eq!(packet.frame.f0_hz, None, "{silence_s}");
        }
    }
}
