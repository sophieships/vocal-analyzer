mod vowel;

use vocal_core::InvalidArgument;
use vocal_core::formant_peaks::{
    PeakFilter, SHIPPED_PEAK_FILTER, estimate_frame_formants, frame_candidates, lpc_order,
};
use vowel::{FORMANTS, RATE, vowel};

const CEILING: f64 = 5_500.0;

#[test]
fn the_shipped_filter_bounds_are_strict() {
    let filter = SHIPPED_PEAK_FILTER;
    assert_eq!(
        filter.verdict(90.0, 100.0, CEILING),
        "below_frequency_floor"
    );
    assert_eq!(filter.verdict(90.5, 100.0, CEILING), "accepted");
    assert_eq!(
        filter.verdict(5_500.0, 100.0, CEILING),
        "above_formant_ceiling"
    );
    assert_eq!(
        filter.verdict(1_000.0, 80.0, CEILING),
        "bandwidth_below_floor"
    );
    assert_eq!(filter.verdict(1_000.0, 80.5, CEILING), "accepted");
    assert_eq!(
        filter.verdict(1_000.0, 2_400.0, CEILING),
        "bandwidth_above_cap"
    );
    assert_eq!(filter.verdict(f64::NAN, 100.0, CEILING), "non_finite");
    assert_eq!(
        filter.verdict(1_000.0, f64::INFINITY, CEILING),
        "non_finite"
    );
    // The frequency checks come before the bandwidth checks.
    assert_eq!(
        filter.verdict(50.0, 5_000.0, CEILING),
        "below_frequency_floor"
    );
}

#[test]
fn a_peak_filter_rejects_bounds_the_reference_rejects() {
    assert_eq!(
        PeakFilter::new(-1.0, 100.0),
        Err(InvalidArgument(
            "min_bandwidth_hz must be finite and non-negative"
        ))
    );
    assert_eq!(
        PeakFilter::new(100.0, 100.0),
        Err(InvalidArgument(
            "max_bandwidth_hz must be finite and above min_bandwidth_hz"
        ))
    );
    assert_eq!(PeakFilter::new(80.0, 2_400.0), Ok(SHIPPED_PEAK_FILTER));
}

#[test]
fn the_lpc_order_grows_with_the_rate_from_a_floor_of_eight() {
    assert_eq!(lpc_order(16_000), 18);
    assert_eq!(lpc_order(8_000), 10);
    assert_eq!(lpc_order(4_000), 8);
}

#[test]
fn a_synthetic_vowel_yields_the_first_three_accepted_poles() {
    let frame = vowel(480);
    let found = frame_candidates(&frame, RATE, CEILING, 1e-4, &SHIPPED_PEAK_FILTER).unwrap();
    let accepted: Vec<f64> = found
        .candidates
        .iter()
        .filter(|c| c.verdict == "accepted")
        .map(|c| c.frequency_hz)
        .collect();
    // Each synthetic formant has an accepted pole near it; broad poles are accepted too.
    for (expected, _) in FORMANTS {
        assert!(
            accepted.iter().any(|f| (f - expected).abs() < 60.0),
            "{expected} in {accepted:?}"
        );
    }
    let formants = estimate_frame_formants(&frame, RATE, CEILING, 1e-4, &SHIPPED_PEAK_FILTER);
    assert_eq!(formants, Ok(Some([accepted[0], accepted[1], accepted[2]])));
}

#[test]
fn candidates_are_in_frequency_order_with_positive_frequencies() {
    let frame = frame_candidates(&vowel(480), RATE, CEILING, 1e-4, &SHIPPED_PEAK_FILTER).unwrap();
    assert_eq!(frame.outcome, "formants");
    assert_eq!(frame.order, 18);
    assert!(frame.candidates.len() <= 9);
    assert!(
        frame
            .candidates
            .windows(2)
            .all(|pair| pair[0].frequency_hz <= pair[1].frequency_hz)
    );
    assert!(frame.candidates.iter().all(|c| c.frequency_hz > 0.0));
}

#[test]
fn silence_and_a_constant_are_below_level() {
    for frame in [vec![0.0; 480], vec![0.3; 480]] {
        let found = frame_candidates(&frame, RATE, CEILING, 1e-4, &SHIPPED_PEAK_FILTER).unwrap();
        assert_eq!((found.outcome, found.order), ("below_level", 0));
        assert!(found.candidates.is_empty());
    }
    // The level gate never drops below 1e-4, whatever min_rms says.
    let quiet: Vec<f64> = vowel(480).iter().map(|s| s * 1e-4).collect();
    let found = frame_candidates(&quiet, RATE, CEILING, 0.0, &SHIPPED_PEAK_FILTER).unwrap();
    assert_eq!(found.outcome, "below_level");
}

#[test]
fn a_frame_too_short_for_order_three_fails_the_fit() {
    let found = frame_candidates(
        &[0.5, -0.5, 0.4, -0.3, 0.2, 0.1],
        RATE,
        CEILING,
        1e-4,
        &SHIPPED_PEAK_FILTER,
    )
    .unwrap();
    // min(18, 6 // 2 - 1) = 2.
    assert_eq!((found.outcome, found.order), ("lpc_failed", 2));
}

#[test]
fn a_non_finite_frame_fails_the_fit() {
    let mut frame = vowel(480);
    frame[10] = f64::NAN;
    let found = frame_candidates(&frame, RATE, CEILING, 1e-4, &SHIPPED_PEAK_FILTER).unwrap();
    assert_eq!((found.outcome, found.order), ("lpc_failed", 18));
    assert_eq!(
        estimate_frame_formants(&frame, RATE, CEILING, 1e-4, &SHIPPED_PEAK_FILTER),
        Ok(None)
    );
}

#[test]
fn a_low_ceiling_leaves_too_few_candidates() {
    let found = frame_candidates(&vowel(480), RATE, 1_000.0, 1e-4, &SHIPPED_PEAK_FILTER).unwrap();
    assert_eq!(found.outcome, "too_few_candidates");
    assert!(
        found
            .candidates
            .iter()
            .any(|c| c.verdict == "above_formant_ceiling")
    );
}

#[test]
fn each_candidate_carries_its_fitted_bandwidth_unrounded() {
    // The deleted Python reference (`_frame_candidates` at caefa5842) on the same 480
    // samples, read back bit for bit from `vowel(480)`. The native fit agrees to 3e-8 Hz
    // on the narrow poles and 2e-5 Hz on the broad ones; a 1e-7 relative bound holds both
    // and is under a tenth of each bandwidth's distance to its nearest 0.1 Hz.
    let expected = [
        (597.1994264385004, 97.60074144423466, "accepted"),
        (860.3899103814007, 1973.7978892715469, "accepted"),
        (1501.4579285393922, 130.50020226213212, "accepted"),
        (2585.1856350591684, 2171.665017760454, "accepted"),
        (2594.6453936374705, 214.22261761570334, "accepted"),
        (3850.574781933794, 3777.557991650725, "bandwidth_above_cap"),
        (
            5660.042358962184,
            1984.8325702124835,
            "above_formant_ceiling",
        ),
        (
            6944.341157483927,
            2033.6327113700197,
            "above_formant_ceiling",
        ),
    ];
    let close = |actual: f64, expected: f64| (actual - expected).abs() <= 1e-7 * expected;
    let found = frame_candidates(&vowel(480), RATE, CEILING, 1e-4, &SHIPPED_PEAK_FILTER).unwrap();
    assert_eq!(found.candidates.len(), expected.len());
    for (candidate, (frequency_hz, bandwidth_hz, verdict)) in found.candidates.iter().zip(expected)
    {
        assert!(close(candidate.frequency_hz, frequency_hz), "{candidate:?}");
        assert!(close(candidate.bandwidth_hz, bandwidth_hz), "{candidate:?}");
        assert_eq!(candidate.verdict, verdict);
    }
}
