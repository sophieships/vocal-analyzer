//! Streaming estimators, fed the same samples in every cut.

use crate::signals::{clip, narrow, noise, offset, random_cuts, split, square, tone, voice};
use vocal_core::burg;
use vocal_core::prob_pitch::{ProbPitchConfig, ProbPitchFrame, track_pitch_viterbi};
use vocal_core::prob_pitch_stream::FixedLagPitchSmoother;
use vocal_core::resampling::{DEFAULT_NUM_TAPS, StreamingDecimator};
use vocal_core::resonance::{ResonanceConfig, StreamingResonanceAccumulator};
use vocal_core::resonance_scale_batch as scale_batch;
use vocal_core::resonance_scale_stream::{
    ResonanceScaleConfig, ResonanceScaleRunner, StreamingResonanceScaleAccumulator,
};
use vocal_core::resonance_snapshot_stream::StreamingSnapshotSession;
use vocal_core::saved::{formants::Score, preprocess_saved_audio};
use vocal_core::sibilant_batch::{Detector, sibilant_batch};
use vocal_core::sibilants::StreamingSibilantAccumulator;

const RATES: [u32; 10] = [
    8_000, 8_001, 11_025, 16_000, 22_050, 44_100, 48_000, 96_000, 191_999, 192_000,
];

/// One piece, single samples with empty pieces between them, and random cuts.
fn cuts(len: usize) -> [Vec<usize>; 3] {
    let ones = (0..2 * len).map(|i| i % 2).collect();
    [vec![len], ones, random_cuts(1, len, 4_000)]
}

fn same(a: &impl core::fmt::Debug, b: &impl core::fmt::Debug) -> bool {
    // Debug prints the shortest text that reads back as the same bits, NaN included.
    format!("{a:?}") == format!("{b:?}")
}

/// Not a clean voice.
fn odd_sounds(seconds: f64, rate: u32) -> Vec<(&'static str, Vec<f64>)> {
    let v = voice(150.0, 0.5, seconds, rate);
    let flat = |x: f64| vec![x; v.len()];
    vec![
        ("empty", vec![]),
        ("one", vec![0.5]),
        ("silence", flat(0.0)),
        ("constant", flat(0.5)),
        ("subnormal", flat(f64::from_bits(1))),
        (
            "largest f32",
            square(150.0, f64::from(f32::MAX), seconds, rate),
        ),
        ("square", square(150.0, 1.0, seconds, rate)),
        ("clipped", clip(&v, 8.0)),
        ("offset voice", offset(&v, 0.4)),
    ]
}

fn pitch(rate: u32) -> FixedLagPitchSmoother {
    FixedLagPitchSmoother::new(rate, ProbPitchConfig::default(), 3).unwrap()
}

fn track(smoother: &mut FixedLagPitchSmoother, x: &[f64], cuts: &[usize]) -> Vec<ProbPitchFrame> {
    let mut out: Vec<_> = split(x, cuts)
        .flat_map(|piece| smoother.push_samples(piece).unwrap())
        .collect();
    out.extend(smoother.flush());
    out
}

#[test]
fn pitch_is_the_same_for_every_cut_and_after_reset_or_refusal() {
    let new = pitch(8_000);
    let x = offset(&voice(150.0, 0.5, 0.15, 8_000), 0.2);
    let mut used = new.clone();
    let expected = track(&mut used, &x, &[x.len()]);
    assert!(expected.iter().any(|f| f.voiced));
    for cuts in cuts(x.len()) {
        // One object throughout, so that an incomplete reset shows.
        used.push_samples(&noise(3, 0.9, 0.111, 8_000)).unwrap();
        used.reset();
        assert!(same(&track(&mut used, &x, &cuts), &expected));
    }
    for bad in [f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
        used.reset();
        let mut out = used.push_samples(&x[..701]).unwrap();
        assert!(used.push_samples(&[0.1, bad]).is_err());
        out.extend(track(&mut used, &x[701..], &[x.len() - 701]));
        assert!(same(&out, &expected));
    }
    let x = &x[..481];
    let expected = track(&mut new.clone(), x, &[x.len()]);
    for split in 0..=x.len() {
        let cuts = [split, x.len() - split];
        assert!(same(&track(&mut new.clone(), x, &cuts), &expected));
    }
}

#[test]
fn a_long_enough_lag_gives_the_whole_recording_path() {
    let cfg = ProbPitchConfig::default();
    for rate in [8_000, 8_001, 22_050, 191_999] {
        let mut x = voice(170.0, 0.5, 0.08, rate);
        x.extend(noise(4, 0.3, 0.02, rate));
        let mut smoother = FixedLagPitchSmoother::new(rate, cfg, 100).unwrap();
        let live = track(&mut smoother, &x, &random_cuts(5, x.len(), 4_000));
        assert!(
            same(&live, &track_pitch_viterbi(x, rate, &cfg).unwrap()),
            "{rate}"
        );
    }
}

#[test]
fn pitch_stays_finite_on_odd_sounds_and_silent_ones_have_none() {
    let rate = 8_000;
    let mut smoother = pitch(rate);
    for (name, x) in odd_sounds(0.07, rate) {
        smoother.reset();
        let frames = track(&mut smoother, &x, &[x.len()]);
        for f in &frames {
            assert!(f.confidence.is_finite() && f.f0_hz.is_none_or(f64::is_finite));
            let silent = ["silence", "constant", "subnormal"].contains(&name);
            assert!(!(silent && f.voiced), "{rate} {name} {f:?}");
        }
    }
}

fn decimate(rate: u32, x: &[f64], cuts: &[usize]) -> Vec<f32> {
    let mut decimator = StreamingDecimator::new(rate, 16_000, DEFAULT_NUM_TAPS).unwrap();
    split(x, cuts).flat_map(|p| decimator.process(p)).collect()
}

#[test]
fn decimation_does_not_depend_on_the_cut() {
    for rate in RATES {
        let x = noise(6, 0.5, 0.02, rate);
        let whole = decimate(rate, &x, &[x.len()]);
        for cuts in cuts(x.len()) {
            let cut = decimate(rate, &x, &cuts);
            assert_eq!(cut.len(), whole.len());
            // At fractional ratios the read position may round one float32 step apart.
            let step = f32::from(rate % 16_000 != 0) * f32::EPSILON;
            for (a, b) in cut.iter().zip(&whole) {
                assert!((a - b).abs() <= step * a.abs().max(0.01), "{rate} {a} {b}");
            }
        }
    }
}

fn live(rate: u32) -> StreamingResonanceAccumulator {
    StreamingResonanceAccumulator::new(rate, ResonanceConfig::default()).unwrap()
}

fn resonance(x: &[f32], cuts: &[usize]) -> (Vec<[f64; 3]>, usize) {
    let mut acc = live(16_000);
    for piece in split(x, cuts) {
        acc.add_samples(piece, 1e-4).unwrap();
    }
    (acc.voiced_rows(), acc.frame_count())
}

#[test]
#[ignore = "known failure: rounding decides a row at the window edge"]
fn the_resonance_window_holds_the_same_rows_for_every_cut() {
    let x = vec![0.0; 22 * 320];
    assert_eq!(resonance(&x, &[640; 11]).1, resonance(&x, &[320; 22]).1);
}

#[test]
#[ignore = "known failure: a refused chunk still advances the clock"]
fn a_refused_chunk_does_not_age_the_resonance_window() {
    let x = narrow(&voice(150.0, 0.5, 0.2, 16_000));
    let mut acc = live(16_000);
    acc.add_samples(&x, 1e-4).unwrap();
    assert!(acc.add_samples(&[f32::NAN; 6_400], 1e-4).is_err());
    acc.add_samples(&x[..320], 1e-4).unwrap();
    assert_eq!(acc.frame_count(), 10);
}

fn scale(x: &[f32], cuts: &[usize]) -> String {
    // Without gates, the first frames already give a number.
    let config = ResonanceScaleConfig {
        min_voiced_frames: 1,
        steady_voiced_frames: 1,
        min_template_variety: 1.0,
        min_margin: 0.0,
        ..ResonanceScaleConfig::default()
    };
    let mut acc = StreamingResonanceScaleAccumulator::new(16_000, config).unwrap();
    for piece in split(x, cuts) {
        acc.add_samples(piece, Some(150.0), piece.len() as f64 / 16_000.0)
            .unwrap();
    }
    format!("{:?}", acc.metrics())
}

#[test]
fn scale_is_the_same_for_every_cut_at_whole_frames() {
    let x = narrow(&voice(150.0, 0.5, 0.15, 16_000));
    let whole = scale(&x, &[x.len()]);
    for cuts in [vec![160; 15], [0, 480].repeat(5), vec![800, 1_600]] {
        assert_eq!(scale(&x, &cuts), whole);
    }
}

fn glide(session: &mut StreamingSnapshotSession, x: &[f32], cuts: &[usize]) -> String {
    session.start_calibration();
    for piece in split(x, cuts) {
        session.accept_samples(piece).unwrap();
    }
    match session.finish_calibration() {
        Ok(summary) => summary.dump(false).unwrap(),
        Err(reason) => reason.to_owned(),
    }
}

#[test]
#[ignore = "known failure: a frame is read before its last samples arrive"]
fn a_frame_waits_for_its_last_samples() {
    let x = narrow(&voice(150.0, 0.5, 0.16, 16_000));
    let snapshot = |cuts| {
        glide(
            &mut StreamingSnapshotSession::new(16_000).unwrap(),
            &x,
            cuts,
        )
    };
    let agree = [
        same(
            &resonance(&x[..640], &[639, 1]),
            &resonance(&x[..640], &[640]),
        ),
        scale(&x[..960], &[801, 159]) == scale(&x[..960], &[960]),
        snapshot(&[128; 20]) == snapshot(&[2_560]),
    ];
    assert_eq!(agree, [true; 3]);
}

fn answer(session: &mut StreamingSnapshotSession, x: &[f32]) -> String {
    let mut answer = |p| session.accept_samples(p).unwrap().dump(false).unwrap();
    // Pieces as long as one window, so the first answer holds the first samples.
    x.chunks(2_400).map(&mut answer).collect()
}

#[test]
fn a_snapshot_forgets_audio_on_reset_and_ignores_refused_audio() {
    let x = narrow(&voice(150.0, 0.5, 0.16, 48_000));
    let mut session = StreamingSnapshotSession::new(48_000).unwrap();
    let summary = glide(&mut session, &x, &[x.len()]);
    assert!(session.has_snapshot());
    let expected = answer(&mut session, &x);
    // Loud enough that a filter tail surviving the reset would change the answer.
    let noise = narrow(&noise(8, 1e6, 0.0333, 48_000));
    session.accept_samples(&noise).unwrap();
    session.reset_input();
    assert!(session.accept_samples(&[0.1, f32::NAN]).is_err());
    assert_eq!(answer(&mut session, &x), expected);
    assert_eq!(glide(&mut session, &x, &[960; 8]), summary);
}

#[test]
fn live_resonance_never_publishes_a_non_finite_or_silent_number() {
    for rate in [8_001, 44_100] {
        for (name, x) in odd_sounds(0.07, rate) {
            let silent = ["empty", "one", "silence", "constant", "subnormal"].contains(&name);
            let mut acc = live(rate);
            let mut runner = ResonanceScaleRunner::new(rate).unwrap();
            for piece in x.chunks(rate as usize / 50) {
                // Overshoot of the largest float32 may be refused, but not published.
                let _ = acc.add_samples(&narrow(piece), 1e-4);
                let _ = runner.step(piece, (!silent).then_some(150.0), 0.02);
            }
            let seen = format!("{rate} {name} {:?} {:?}", acc.metrics(), runner.metrics());
            assert!(!seen.contains("NaN") && !seen.contains("inf)"), "{seen}");
            assert!(!silent || acc.voiced_rows().is_empty(), "{seen}");
            if rate >= 16_000 && silent {
                let mut s = StreamingSnapshotSession::new(rate).unwrap();
                let got = glide(&mut s, &narrow(&x), &[x.len()]);
                assert_eq!(got, "insufficient_voiced_frames", "{rate} {name}");
            }
        }
    }
}

#[test]
fn saved_formants_do_not_depend_on_the_blocks() {
    // Longer than one 8 s block.
    let x = clip(&noise(9, 0.5, 8.6, 8_000), 1.5);
    let whole = burg::track(&x, 8_000, 1_000, 2).unwrap();
    let mut plan = burg::Plan::new(x.len(), 8_000, 1_000, 2).unwrap();
    let times: Vec<f64> = whole.iter().map(|r| r[0]).collect();
    let mut score = Score::new(x.len(), 8_000, 1_000, 2, times).unwrap();
    let mut frames = Vec::new();
    while let Some(range) = plan.input() {
        assert_eq!(score.input(), Some(range.clone()));
        let good = x[range].to_vec();
        let mut bad = good.clone();
        bad[good.len() / 2] = f64::NAN;
        for refused in [&good[1..], &bad, &[]] {
            assert!(plan.append(refused, &mut frames).is_err());
            assert!(score.append(refused).is_err());
        }
        plan.append(&good, &mut frames).unwrap();
        score.append(&good).unwrap();
    }
    assert!(same(&frames, &whole));
    let missing = |v: f64| if v == 0.0 { f64::NAN } else { v };
    let rows: Vec<f64> = whole
        .iter()
        .flat_map(|r| r[1..].iter().map(|v| missing(*v)))
        .collect();
    let expected = vocal_core::saved::measure("score", &rows, &[], &[]).unwrap();
    assert!(same(&score.finish().unwrap(), &expected));
}

#[test]
fn saved_audio_keeps_its_length_silence_and_level() {
    for rate in RATES {
        for (total, level) in [(1, 0.5), (2, 0.5), (800, 0.5), (800, 0.0)] {
            let mut plan = preprocess_saved_audio(total, rate, true, 0.0).unwrap();
            assert_eq!(plan.input(), Some(0..total));
            let x = vec![level; total];
            assert!(plan.append(&x[1..]).is_err());
            plan.append(&x).unwrap();
            assert!(plan.input().is_none() && plan.append(&[]).is_err());
            let out = plan.finish().unwrap();
            let len = libm::round(total as f64 * 16_000.0 / f64::from(rate)) as usize;
            // No output means that the host keeps its own samples.
            assert_eq!(out.len(), if rate > 16_000 { len } else { 0 });
            assert!(out.iter().all(|v| v.abs() <= 2.0 * level), "{out:?}");
        }
    }
}

#[test]
fn a_saved_scale_block_must_be_whole_and_finite() {
    for rate in [8_001, 192_000] {
        let x = voice(150.0, 0.5, 0.1, rate);
        let mut plan = scale_batch::Plan::new(x.len(), rate, &[0.05], &[150.0]).unwrap();
        assert!(plan.finish().is_err());
        for refused in [&x[1..], &[], &vec![f64::NAN; x.len()]] {
            assert!(plan.append(refused).is_err());
        }
        plan.append(&x).unwrap();
        assert!(plan.append(&x).is_err());
        assert!(plan.finish().is_ok());
    }
}

#[test]
fn sibilants_do_not_depend_on_where_the_source_is_split() {
    let hiss = noise(10, 0.3, 0.09, 48_000);
    let x: Vec<f64> = hiss.windows(2).map(|w| w[1] - w[0]).collect();
    let pcm: Vec<f64> = tone(6_000.0, 0.3, 0.09, 16_000);
    let whole = sibilant_batch(&pcm, &[], &x, 48_000.0, &[]);
    assert!(whole.iter().all(Option::is_some));
    for split in (1..x.len()).step_by(120) {
        let mut detector = Detector::default();
        let first = &x[..(split + 1_200).min(x.len())];
        detector.block([&pcm, &[], first, &[]], 48_000.0, 0, split);
        let cut = detector.block([&pcm, &[], &x[split..], &[]], 48_000.0, split, 0);
        assert!(same(&cut, &whole), "{split}");
    }
}

#[test]
fn live_sibilants_are_bounded_and_withheld_without_a_hiss() {
    for (name, x) in odd_sounds(0.3, 16_000) {
        let mut acc = StreamingSibilantAccumulator::new(16_000, 0.1).unwrap();
        for (i, frame) in x.chunks(400).enumerate() {
            acc.add_samples(frame, i as f64 * 0.025, false).unwrap();
            assert!(acc.frame_count() <= 6);
        }
        assert_eq!(acc.metrics().center_of_gravity_hz, None, "{name}");
    }
}

#[test]
#[ignore = "known failure: a sample near the float64 limit gives NaN"]
fn saved_audio_is_finite_or_refused() {
    let mut plan = preprocess_saved_audio(1, 16_001, true, 0.0).unwrap();
    let refused = plan.append(&[f64::MAX]).is_err();
    let finite = |out: Vec<f64>| out.iter().all(|v| v.is_finite());
    assert!(refused || plan.finish().map_or(true, finite));
}

#[test]
fn a_reset_forgets_the_gap_between_disjoint_windows() {
    // A hop longer than the window leaves samples to skip before the next window.
    let config = ProbPitchConfig {
        hop_s: 0.075,
        ..ProbPitchConfig::default()
    };
    let x = voice(150.0, 0.5, 0.3, 8_000);
    let mut smoother = FixedLagPitchSmoother::new(8_000, config, 0).unwrap();
    let first = smoother.push_samples(&x[..500]).unwrap();
    smoother.reset();
    assert_eq!(smoother.push_samples(&x[..500]).unwrap(), first);
}

#[test]
fn exactly_the_lag_is_held_back() {
    let mut smoother = pitch(8_000);
    smoother
        .push_samples(&voice(150.0, 0.5, 0.15, 8_000))
        .unwrap();
    assert_eq!(smoother.flush().len(), 3);
}

#[test]
fn a_long_silence_clears_the_scale() {
    let config = ResonanceScaleConfig {
        min_voiced_frames: 1,
        steady_voiced_frames: 1,
        min_template_variety: 1.0,
        min_margin: 0.0,
        silence_reset_s: 0.1,
        ..ResonanceScaleConfig::default()
    };
    let x = narrow(&voice(150.0, 0.5, 0.15, 16_000));
    let after = |before: &[f32], f0| {
        let mut acc = StreamingResonanceScaleAccumulator::new(16_000, config).unwrap();
        acc.add_samples(before, f0, 0.15).unwrap();
        acc.add_samples(&[0.0; 1_600], None, 0.1).unwrap();
        acc.add_samples(&x, Some(150.0), 0.15).unwrap();
        let metrics = acc.metrics();
        assert!(metrics.scale.is_some());
        format!("{metrics:?}")
    };
    assert_eq!(after(&x, Some(150.0)), after(&[0.0; 2_400], None));
}
