//! The trusted-anchor rules, checked from states real takes reach only by accident: each
//! case seeds the anchors and the prior directly, as the Python reference's tests did.

use super::*;

const RATE: u32 = 16_000;

fn analyzer() -> StreamingAnalyzer {
    let config = AnalyzerConfig::from_json(
        r#"{"schema_version": "realtime-config-v1", "sample_rate_hz": 16000,
            "enabled_metrics": ["levels", "pitch"]}"#,
    )
    .unwrap();
    StreamingAnalyzer::new(config).unwrap()
}

fn seeded(anchors: &[f64]) -> StreamingAnalyzer {
    let mut live = analyzer();
    live.pitch_trusted_f0s.extend(anchors.iter().copied());
    live.pitch_prior_f0 = None;
    live
}

/// A weak tone in seeded noise: voiced on its own only at moderate confidence, below
/// `PITCH_STANDALONE_CONFIDENCE`, like breath, aspiration or a sibilant's edge.
fn breathy(frequency_hz: f64, seconds: f64) -> Vec<f32> {
    let mut state: u64 = 99;
    (0..(seconds * f64::from(RATE)) as usize)
        .map(|n| {
            state = state
                .wrapping_mul(6_364_136_223_846_793_005)
                .wrapping_add(1_442_695_040_888_963_407);
            let uniform = (state >> 11) as f64 / (1u64 << 53) as f64 - 0.5;
            let phase = core::f64::consts::TAU * frequency_hz * n as f64 / f64::from(RATE);
            (0.12 * libm::sin(phase) + 0.3464 * uniform) as f32
        })
        .collect()
}

fn feed(live: &mut StreamingAnalyzer, samples: &[f32], start_s: f64) -> Vec<FrameMetrics> {
    let mut frames = Vec::new();
    for (index, chunk) in samples.chunks(320).enumerate() {
        let timestamp_s = start_s + index as f64 * 0.02;
        let packets = live
            .accept_samples(chunk, RATE, timestamp_s, &mut || 0.0)
            .unwrap();
        frames.extend(packets.into_iter().map(|packet| packet.frame));
    }
    frames
}

fn voiced(frames: &[FrameMetrics]) -> usize {
    frames.iter().filter(|frame| frame.voiced).count()
}

#[test]
fn the_breathy_phrase_is_voiced_only_against_a_full_set_of_anchors() {
    assert_eq!(
        voiced(&feed(&mut analyzer(), &breathy(175.0, 0.160), 0.0)),
        0
    );
    assert!(voiced(&feed(&mut seeded(&[170.0; 3]), &breathy(175.0, 0.160), 0.0)) > 0);
}

#[test]
fn trusted_anchors_expire_with_silence_when_no_prior_is_held() {
    // A released prior whose free re-estimate is demoted or unvoiced leaves the anchors
    // without a prior. The silence must still retire them, or a moderate phrase minutes
    // later is accepted against stale context.
    let mut live = seeded(&[170.0; 3]);
    feed(
        &mut live,
        &vec![0.0; (0.400 * f64::from(RATE)) as usize],
        0.0,
    );
    assert!(live.pitch_trusted_f0s.is_empty());
    assert_eq!(voiced(&feed(&mut live, &breathy(175.0, 0.160), 0.400)), 0);
}

#[test]
fn two_anchors_are_not_a_quorum() {
    // The median of a split pair lies between registers: (170, 500) reads 335, within
    // 1.4 of a 430 Hz moderate frame that agrees with neither. Three anchors with that
    // median accept the same phrase, so the pair is refused for being two.
    assert!(
        voiced(&feed(
            &mut seeded(&[170.0, 335.0, 500.0]),
            &breathy(430.0, 0.200),
            0.0
        )) > 0
    );
    assert_eq!(
        voiced(&feed(
            &mut seeded(&[170.0, 500.0]),
            &breathy(430.0, 0.200),
            0.0
        )),
        0
    );
}
