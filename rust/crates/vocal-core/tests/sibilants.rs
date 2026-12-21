use core::f64::consts::PI;

use vocal_core::InvalidArgument;
use vocal_core::sibilant_frames::{
    SibilantCandidateFrame, SibilantResult, aggregate_sibilant_segments, build_sibilant_frame_view,
    decide_sibilant_candidate_frame, form_sibilant_segments, sibilant_spectral_moments,
};
use vocal_core::sibilants::StreamingSibilantAccumulator;

const RATE: f64 = 16_000.0;
const FRAME: usize = 400;

fn sine(frequency_hz: f64, length: usize) -> Vec<f64> {
    (0..length)
        .map(|index| 0.5 * libm::sin(2.0 * PI * frequency_hz * index as f64 / RATE))
        .collect()
}

fn frame(start_time: f64, end_time: f64, cog: f64) -> SibilantCandidateFrame {
    SibilantCandidateFrame {
        start_time,
        end_time,
        center_time: (start_time + end_time) / 2.0,
        center_of_gravity_hz: cog,
        spread_hz: 500.0,
        skewness: 0.25,
        kurtosis: 3.0,
        high_band_ratio: 0.9,
        high_band_db_relative: 0.0,
        zero_crossing_rate: 9_000.0,
    }
}

#[test]
fn a_6_khz_tone_is_a_high_band_candidate() {
    let view = build_sibilant_frame_view(&sine(6_000.0, FRAME), RATE, 0.5).unwrap();
    assert_eq!(
        (view.start_time, view.end_time, view.center_time),
        (0.5, 0.525, 0.5125)
    );
    assert_eq!((view.freqs.len(), view.power.len()), (201, 201));
    assert!(view.high_power / view.total_power > 0.99);
    // Twelve thousand sign changes a second, give or take one in the 25 ms frame.
    assert!((view.zero_crossing_rate - 12_000.0).abs() <= 40.0);

    let candidate = decide_sibilant_candidate_frame(&view, view.high_power).unwrap();
    assert_eq!(candidate.high_band_db_relative, 0.0);
    assert!((candidate.center_of_gravity_hz - 6_000.0).abs() < 50.0);
    assert_eq!(candidate.zero_crossing_rate, view.zero_crossing_rate);
}

#[test]
fn quiet_low_and_silent_frames_are_rejected() {
    let tone = build_sibilant_frame_view(&sine(6_000.0, FRAME), RATE, 0.0).unwrap();
    // 60 dB below the trailing peak.
    assert_eq!(
        decide_sibilant_candidate_frame(&tone, tone.high_power * 1e6),
        None
    );
    assert_eq!(decide_sibilant_candidate_frame(&tone, 0.0), None);
    let low = build_sibilant_frame_view(&sine(1_500.0, FRAME), RATE, 0.0).unwrap();
    assert_eq!(decide_sibilant_candidate_frame(&low, low.high_power), None);
    assert_eq!(build_sibilant_frame_view(&[0.0; FRAME], RATE, 0.0), None);
    assert_eq!(
        build_sibilant_frame_view(&sine(6_000.0, FRAME), 8_000.0, 0.0),
        None
    );
}

#[test]
fn segments_merge_gaps_up_to_one_hop_and_keep_40_ms_or_longer() {
    let merged = form_sibilant_segments(&[
        frame(0.000, 0.025, 6_000.0),
        frame(0.035, 0.060, 6_000.0),
        frame(0.200, 0.225, 6_000.0),
        frame(0.236, 0.261, 6_000.0),
    ]);
    assert_eq!(merged.len(), 1);
    assert_eq!((merged[0].start_time, merged[0].end_time), (0.0, 0.06));
    assert_eq!(merged[0].frames.len(), 2);

    let short = form_sibilant_segments(&[frame(0.0, 0.039, 6_000.0)]);
    assert!(short.is_empty());
    let exact = form_sibilant_segments(&[frame(0.0, 0.040, 6_000.0)]);
    assert_eq!(exact.len(), 1);
}

#[test]
fn a_segment_needs_a_median_center_of_gravity_of_4500_hz() {
    let segment = |cogs: [f64; 2]| {
        form_sibilant_segments(&[frame(0.0, 0.025, cogs[0]), frame(0.02, 0.045, cogs[1])])
    };
    assert_eq!(segment([4_000.0, 5_000.0]).len(), 1);
    assert!(segment([4_000.0, 4_999.0]).is_empty());
}

#[test]
fn the_aggregate_is_the_median_of_segment_medians() {
    let segments = form_sibilant_segments(&[
        frame(0.0, 0.025, 5_000.0),
        frame(0.02, 0.045, 6_000.0),
        frame(0.5, 0.525, 7_000.04),
        frame(0.52, 0.545, 7_000.06),
        frame(0.53, 0.555, 7_000.08),
    ]);
    let result = aggregate_sibilant_segments(&segments, "energy").unwrap();
    // Segment medians 5500 and 7000.06: their mean.
    assert_eq!(result.center_of_gravity_hz, 6_250.0);
    assert_eq!(
        (result.spread_hz, result.skewness, result.kurtosis),
        (500.0, 0.25, 3.0)
    );
    assert_eq!(result.segment_count, 2);
    assert_eq!(result.total_duration_s, 0.1);
    assert_eq!(result.method, "energy");
    assert_eq!(aggregate_sibilant_segments(&[], "energy"), None);
}

#[test]
fn the_accumulator_reports_three_segments_as_moderate() {
    let mut accumulator = StreamingSibilantAccumulator::new(16_000, 2.0).unwrap();
    assert_eq!(accumulator.metrics().reasons, ["warming_up"]);
    let tone = sine(6_000.0, FRAME);
    let silence = [0.0; FRAME];
    for index in 0..30 {
        let start = f64::from(index) * 0.02;
        let samples = if index % 10 < 4 {
            &tone[..]
        } else {
            &silence[..]
        };
        accumulator.add_samples(samples, start, false).unwrap();
    }
    let estimate = accumulator.metrics();
    assert_eq!(estimate.confidence, "moderate");
    assert_eq!(estimate.reasons, ["trailing_window"]);
    assert_eq!(estimate.segment_count, 3);
    // Four frames 20 ms apart cover 0.085 s each.
    assert_eq!(estimate.total_duration_s, 0.255);
    assert_eq!(accumulator.frame_count(), 30);
}

#[test]
fn a_voiced_frame_is_vetoed() {
    let mut accumulator = StreamingSibilantAccumulator::new(16_000, 1.0).unwrap();
    let tone = sine(6_000.0, FRAME);
    assert_eq!(accumulator.add_samples(&tone, 0.0, true).unwrap(), None);
    assert!(
        accumulator
            .add_samples(&tone, 0.02, false)
            .unwrap()
            .is_some()
    );
}

#[test]
fn mismatched_spectrum_lengths_cannot_yield_partial_moments() {
    let frequencies = [5000.0, 6000.0, 7000.0];
    assert_eq!(
        sibilant_spectral_moments(&frequencies, &[1.0, 2.0], 1000.0, 8000.0),
        None
    );
}

#[test]
fn rejecting_a_candidate_leaves_the_frame_clock_unchanged() {
    for end in [1.5, f64::NAN] {
        let mut accumulator = StreamingSibilantAccumulator::new(16_000, 1.0).unwrap();
        accumulator.add_decision(0.0, 0.025, None).unwrap();
        assert!(
            accumulator
                .add_decision(1.0, 1.025, Some(frame(1.0, end, 6000.0)))
                .is_err()
        );
        accumulator.add_decision(0.02, 0.045, None).unwrap();
        assert_eq!(accumulator.frame_count(), 2);
    }
}

#[test]
fn the_accumulator_rejects_bad_times_and_low_rates() {
    let mut accumulator = StreamingSibilantAccumulator::new(16_000, 1.0).unwrap();
    accumulator.add_samples(&[0.1; 10], 1.0, false).unwrap();
    assert_eq!(
        accumulator.add_samples(&[0.1; 10], 0.5, false),
        Err(InvalidArgument("start_time_s must be monotonic"))
    );
    assert_eq!(
        accumulator.add_samples(&[], 2.0, false),
        Err(InvalidArgument(
            "end_time_s must be greater than start_time_s"
        ))
    );
    assert_eq!(
        accumulator.add_samples(&[0.1], -1.0, false),
        Err(InvalidArgument(
            "start_time_s must be finite and non-negative"
        ))
    );
    let mut low = StreamingSibilantAccumulator::new(8_000, 1.0).unwrap();
    low.add_samples(&sine(3_000.0, 200), 0.0, false).unwrap();
    assert_eq!(low.metrics().reasons, ["insufficient_signal"]);
    assert_eq!(
        StreamingSibilantAccumulator::new(16_000, 0.0).unwrap_err(),
        InvalidArgument("window_duration_s must be finite and positive")
    );
}

fn result_with(values: [f64; 5]) -> SibilantResult {
    SibilantResult {
        center_of_gravity_hz: values[0],
        spread_hz: values[1],
        skewness: values[2],
        kurtosis: values[3],
        segment_count: 3,
        total_duration_s: values[4],
        method: "energy",
    }
}

// Each value is a multiple of 1/16, so binary holds it exactly, and it lies half-way
// between two tenths (center, spread) or two thousandths (the rest); Python's round
// takes the even one.
#[test]
fn rounded_takes_the_even_step_at_each_exact_half_way_point() {
    let down = result_with([5_848.25, 1_116.25, 0.3125, 1.8125, 0.5625]).rounded();
    assert_eq!(
        down,
        SibilantResult {
            center_of_gravity_hz: 5_848.2,
            spread_hz: 1_116.2,
            skewness: 0.312,
            kurtosis: 1.812,
            segment_count: 3,
            total_duration_s: 0.562,
            method: "energy",
        }
    );
    let up = result_with([5_848.75, 1_116.75, 0.6875, 1.9375, 0.4375]).rounded();
    assert_eq!(up.center_of_gravity_hz, 5_848.8);
    assert_eq!(up.spread_hz, 1_116.8);
    assert_eq!(up.skewness, 0.688);
    assert_eq!(up.kurtosis, 1.938);
    assert_eq!(up.total_duration_s, 0.438);
}

// Each literal is a decimal half-way point that binary cannot hold. Python's round
// rounds the stored value, which lies just above or below the half-way point; NumPy's
// np.round scales by a power of ten, lands on the half-way point and takes the even
// step, the other way.
#[test]
fn rounded_rounds_the_stored_value_where_numpy_rounds_the_other_way() {
    let rounded = result_with([
        5_848.05, // 5848.0500000000001... -> 5848.1 (NumPy 5848.0)
        1_116.35, // 1116.3499999999999... -> 1116.3 (NumPy 1116.4)
        0.3405,   // 0.34050000000000002486... -> 0.341 (NumPy 0.34)
        1.8145,   // 1.81450000000000000177... -> 1.815 (NumPy 1.814)
        0.5615,   // 0.5614999999999999... -> 0.561 (NumPy 0.562)
    ])
    .rounded();
    assert_eq!(rounded.center_of_gravity_hz, 5_848.1);
    assert_eq!(rounded.spread_hz, 1_116.3);
    assert_eq!(rounded.skewness, 0.341);
    assert_eq!(rounded.kurtosis, 1.815);
    assert_eq!(rounded.total_duration_s, 0.561);
}

#[test]
fn the_trailing_peak_stays_while_its_end_equals_the_cutoff() {
    // 4,096 samples at 16,384 Hz last exactly 0.25 s. The loud frame ends at 0.5 s; the
    // quiet one ends at 2.5 s, so the 2 s window's cutoff is 0.5 s and the loud frame's
    // peak still sets the level threshold that the quiet frame, 60 dB down, fails.
    let tone = |scale: f64| -> Vec<f64> {
        (0..4_096)
            .map(|index| scale * 0.5 * libm::sin(2.0 * PI * 6_000.0 * index as f64 / 16_384.0))
            .collect()
    };
    let mut alone = StreamingSibilantAccumulator::new(16_384, 2.0).unwrap();
    assert!(
        alone
            .add_samples(&tone(1e-3), 2.25, false)
            .unwrap()
            .is_some()
    );

    let mut accumulator = StreamingSibilantAccumulator::new(16_384, 2.0).unwrap();
    assert!(
        accumulator
            .add_samples(&tone(1.0), 0.25, false)
            .unwrap()
            .is_some()
    );
    assert_eq!(
        accumulator.add_samples(&tone(1e-3), 2.25, false).unwrap(),
        None
    );
    assert_eq!(accumulator.frame_count(), 2);
}
