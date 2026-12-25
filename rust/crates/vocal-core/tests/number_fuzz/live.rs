//! The live analyzer under sound, settings, clocks and cuts no microphone sends.

use std::collections::BTreeMap;

use vocal_core::analyzer::StreamingAnalyzer;
use vocal_core::config::AnalyzerConfig;
use vocal_core::packet::{Packet, packets_json};
use vocal_core::pitch::{PITCH_PREVIEW_SOURCE, PitchEstimate};
use vocal_core::rolling_stats::RollingPitchStats;
use vocal_core::session::accept_pcm_json;

use crate::signals::{clip, narrow, noise, offset, random_cuts, square, voice};

const BASE: &str = r#""levels","pitch","rolling_pitch","sibilants","quality","resonance""#;

fn try_live(rate: u32, extra: &str) -> Result<StreamingAnalyzer, String> {
    // The resonance scale refuses rates below its own 16 kHz.
    let scale = if rate >= 16_000 {
        r#","resonance_scale""#
    } else {
        ""
    };
    let config = AnalyzerConfig::from_json(&format!(
        r#"{{"schema_version":"realtime-config-v1","sample_rate_hz":{rate},"enabled_metrics":[{BASE}{scale}]{extra}}}"#
    ))
    .map_err(|error| error.0)?;
    StreamingAnalyzer::new(config).map_err(|error| error.0.to_owned())
}

fn live(rate: u32) -> StreamingAnalyzer {
    try_live(rate, "").unwrap()
}

/// The 20 ms packet the microphone worklet sends.
fn hop(rate: u32) -> usize {
    (f64::from(rate) * 0.02).round_ties_even() as usize
}

fn every(len: usize, step: usize) -> Vec<usize> {
    let mut cuts = vec![step; len / step];
    cuts.push(len % step);
    cuts
}

/// Feed the chunks with the timestamps a sample counter gives them, as both hosts do.
/// Serialization refuses a non-finite number, so every packet passes through it.
fn feed(live: &mut StreamingAnalyzer, samples: &[f32], cuts: &[usize]) -> Vec<Packet> {
    let rate = live.config().sample_rate_hz;
    let (mut sent, mut packets) = (0, Vec::new());
    for &cut in cuts {
        let time = sent as f64 / f64::from(rate);
        let chunk = &samples[sent..sent + cut];
        let new = live
            .accept_samples(chunk, rate, time, &mut || 0.0)
            .unwrap_or_else(|error| panic!("{rate} Hz, sample {sent}: {}", error.0));
        packets_json(&new).unwrap();
        packets.extend(new);
        sent += cut;
    }
    packets
}

fn speech(rate: u32) -> Vec<f32> {
    let mut signal = voice(140.0, 0.4, 0.2, rate);
    signal.extend(noise(3, 0.05, 0.1, rate));
    signal.extend(voice(230.0, 0.4, 0.2, rate));
    narrow(&signal)
}

#[test]
fn hostile_sound_gives_finite_packets_at_every_rate() {
    for rate in [8_000, 8_001, 11_025, 37_800, 191_999] {
        let seconds = 0.14;
        let clean = voice(140.0, 0.5, seconds, rate);
        let n = clean.len();
        for signal in [
            narrow(&clip(&clean, 20.0)),
            narrow(&offset(&clean, 0.9)),
            vec![0.0; n],
            vec![1.0; n],
            vec![f32::MIN_POSITIVE; n],
            narrow(&square(200.0, 1e-45, seconds, rate)),
            narrow(&square(200.0, 1e30, seconds, rate)),
        ] {
            let packets = feed(&mut live(rate), &signal, &random_cuts(3, n, 2 * hop(rate)));
            assert_eq!(packets.len(), n.div_ceil(hop(rate)));
        }
    }
}

#[test]
fn every_accepted_setting_runs_or_is_refused_at_the_start() {
    for rate in [8_000, 16_001] {
        let signal = narrow(&voice(140.0, 0.5, 0.25, rate));
        for (packet, window) in [(0.01, 0.1), (0.0101, 30.0), (1.0, 1.0)] {
            for (floor, ceiling) in [
                (1e-300, 600.0),
                (20.0, 600.0),
                (75.0, 0.449 * f64::from(rate)),
                (75.0, 0.5 * f64::from(rate)),
                (399.0, 400.0),
                (1e300, 1e308),
            ] {
                let extra = format!(
                    r#","packet_duration_s":{packet:?},"rolling_window_s":{window:?},"pitch_floor_hz":{floor:?},"pitch_ceiling_hz":{ceiling:?},"min_level_dbfs":-120"#
                );
                if let Ok(mut live) = try_live(rate, &extra) {
                    feed(&mut live, &signal, &[signal.len()]);
                }
            }
        }
    }
}

#[test]
fn cuts_at_whole_hops_give_the_same_packets() {
    for rate in [8_001, 16_000] {
        let signal = speech(rate);
        let hop = hop(rate);
        let expected = feed(&mut live(rate), &signal, &every(signal.len(), hop));
        for cuts in [vec![signal.len()], every(signal.len(), 3 * hop)] {
            let mut packets = feed(&mut live(rate), &signal, &cuts);
            assert_eq!(packets.len(), expected.len());
            for (packet, expected) in packets.iter_mut().zip(&expected) {
                // Only a time added up from another chunk start may round differently.
                assert!((packet.timestamp_s - expected.timestamp_s).abs() < 1e-9);
                assert!((packet.frame.timestamp_s - expected.frame.timestamp_s).abs() < 1e-9);
                packet.timestamp_s = expected.timestamp_s;
                packet.frame.timestamp_s = expected.frame.timestamp_s;
                assert_eq!(packet, expected, "{rate} Hz");
            }
        }
    }
}

/// Finalized pitch by the time of the sound it describes, in milliseconds.
fn pitch_path(packets: &[Packet]) -> BTreeMap<u64, Option<f64>> {
    packets
        .iter()
        .filter(|packet| !packet.frame.reasons.contains(&"warming_up"))
        .map(|p| (libm::round(p.frame.timestamp_s * 1e3) as u64, p.frame.f0_hz))
        .collect()
}

#[test]
fn cuts_inside_a_hop_leave_the_finalized_pitch_alone() {
    let rate = 16_000;
    let signal = speech(rate);
    // One 10 ms packet per pitch frame shows the whole path.
    let extra = r#","packet_duration_s":0.01"#;
    let mut fine = try_live(rate, extra).unwrap();
    let expected = pitch_path(&feed(&mut fine, &signal, &every(signal.len(), 160)));
    for cuts in [
        every(signal.len(), 128),
        every(signal.len(), 321),
        random_cuts(9, signal.len(), 900),
    ] {
        let path = pitch_path(&feed(&mut live(rate), &signal, &cuts));
        assert!(path.len() > 10);
        for (time, f0) in path {
            assert_eq!(expected.get(&time), Some(&f0), "at {time} ms");
        }
    }
}

#[test]
fn a_rejected_chunk_leaves_no_trace() {
    let rate = 16_000;
    let signal = speech(rate);
    let expected = feed(&mut live(rate), &signal, &every(signal.len(), 320));
    let mut attacked = live(rate);
    let mut packets = Vec::new();
    for (index, chunk) in signal.chunks(320).enumerate() {
        let time = (index * 320) as f64 / f64::from(rate);
        for bad in [f32::NAN, f32::INFINITY, f32::NEG_INFINITY] {
            let mut poisoned = chunk.to_vec();
            poisoned[index % chunk.len()] = bad;
            let refused = attacked.accept_samples(&poisoned, rate, time, &mut || 0.0);
            assert!(refused.is_err());
            let bytes: Vec<u8> = poisoned.iter().flat_map(|s| s.to_le_bytes()).collect();
            let meta = format!(r#"{{"timestamp_s":{time:?}}}"#);
            assert!(accept_pcm_json(&mut attacked, &bytes, &meta, &mut || 0.0).is_err());
            assert!(accept_pcm_json(&mut attacked, &bytes[..5], &meta, &mut || 0.0).is_err());
        }
        for bad in [f64::NAN, f64::INFINITY, -1.0, time - 0.5] {
            if index > 0 {
                let refused = attacked.accept_samples(chunk, rate, bad, &mut || 0.0);
                assert!(refused.is_err());
            }
        }
        assert!(
            attacked
                .accept_samples(chunk, 8_000, time, &mut || 0.0)
                .is_err()
        );
        packets.extend(
            attacked
                .accept_samples(chunk, rate, time, &mut || 0.0)
                .unwrap(),
        );
    }
    assert_eq!(packets, expected);
}

#[test]
fn clocks_that_jump_or_run_to_the_end_of_f64_are_survived() {
    let signal = speech(16_000);
    for (start, step) in [
        (0.0, 1e6),
        (1e15, 0.02),
        (f64::MAX, 0.0),
        (0.0, f64::MAX / 1e3),
    ] {
        let mut live = live(16_000);
        for (index, chunk) in signal.chunks(320).enumerate() {
            let time = start + index as f64 * step;
            let packets = live
                .accept_samples(chunk, 16_000, time, &mut || 0.0)
                .unwrap();
            packets_json(&packets).unwrap();
        }
    }
}

#[test]
#[ignore = "known failure: the anti-alias filter overflows float32 after consuming the sound"]
fn finite_sound_at_full_float_range_is_analyzed() {
    // One sample at 16 kHz passes through unfiltered, so only higher rates overflow.
    let signal = [f32::MAX; 220];
    feed(&mut live(48_000), &signal, &[signal.len()]);
}

#[test]
#[ignore = "known failure: pitch times run backward when a valid clock advances under 10 ms"]
fn a_clock_that_never_goes_backward_is_accepted() {
    let mut live = live(16_000);
    for index in 0..12 {
        let result = live.accept_samples(&[0.0; 320], 16_000, 0.0, &mut || 0.0);
        assert!(result.is_ok(), "chunk {index}: {result:?}");
    }
}

/// Dispersion readings of a steady vowel after its first 400 ms.
fn settled_resonance(rate: u32, step: usize) -> Vec<f64> {
    let signal = narrow(&voice(140.0, 0.4, 0.6, rate));
    feed(&mut live(rate), &signal, &every(signal.len(), step))
        .iter()
        .skip(20)
        .filter_map(|packet| packet.resonance.as_ref()?.formant_dispersion_hz)
        .collect()
}

#[test]
#[ignore = "known failure: a chunk ending inside a hop repeats and skips sound in the resonance"]
fn a_steady_vowel_keeps_its_resonance_when_chunks_split_hops() {
    // Cuts still move the frames within the glottal period. For this vowel that shifts the
    // reading by under 5%, while repeated and skipped sound shifts it by a fifth.
    for (rate, step) in [(48_000, 128), (16_000, 321)] {
        let expected = settled_resonance(rate, hop(rate))[0];
        let readings = settled_resonance(rate, step);
        assert!(!readings.is_empty());
        for reading in readings {
            assert!(
                (reading / expected - 1.0).abs() < 0.05,
                "{rate} Hz in chunks of {step}: {reading} against {expected}"
            );
        }
    }
}

#[test]
#[ignore = "known failure: a long packet evicts sound before a long pitch window reads it"]
fn a_long_packet_loses_no_voiced_sound() {
    let extra = r#","packet_duration_s":1.0,"rolling_window_s":1.0,"pitch_floor_hz":2.1"#;
    let signal = narrow(&voice(140.0, 0.4, 2.0, 16_000));
    let packets = feed(&mut try_live(16_000, extra).unwrap(), &signal, &[32_000]);
    let voiced_s = packets[1].resonance_scale.as_ref().unwrap().voiced_s;
    // The pitch trails the sound by 100 ms and half its two-period window; the harmonic
    // window takes 50 ms to fill.
    let heard_s = 2.0 - 0.1 - 1.0 / 2.1 - 0.05;
    assert!(voiced_s > heard_s - 0.02, "{voiced_s} s of {heard_s} s");
}

#[test]
#[ignore = "known failure: pitch history expires by the clock alone and grows when it stands still"]
fn pitch_history_is_bounded_when_the_clock_stands_still() {
    let mut stats = RollingPitchStats::new(0.1, 3).unwrap();
    let estimate = PitchEstimate {
        f0_hz: Some(200.0),
        confidence: 0.9,
        voiced: true,
        window_duration_s: 0.05,
        source: PITCH_PREVIEW_SOURCE,
        prior_override: false,
    };
    for _ in 0..20_000 {
        stats.add(1.0, &estimate).unwrap();
    }
    // The longest window, 30 s, holds about 3,000 pitch frames 10 ms apart.
    assert!(stats.rolling_frame_count() < 6_000);
}

#[test]
fn a_pitch_time_lies_inside_a_chunk_when_the_clock_jumps() {
    let signal = narrow(&voice(140.0, 0.4, 0.5, 16_000));
    let mut live = live(16_000);
    for (index, chunk) in signal.chunks(320).enumerate() {
        let time = index as f64 * 1e6;
        for packet in live
            .accept_samples(chunk, 16_000, time, &mut || 0.0)
            .unwrap()
        {
            let into_chunk_s = packet.frame.timestamp_s % 1e6;
            assert!(into_chunk_s < 0.0201, "{}", packet.frame.timestamp_s);
        }
    }
}
