//! What the singer is asked for once the last target has passed, and at the tolerance edge.
//!
//! The last target may come before the exercise ends. The exercise loops on its own
//! duration, so the last value holds from its time until the pass is over.

use vocal_core::exercise_scoring::{
    ErrorUnit, ExerciseDefinition, ExerciseFrame, ExerciseKind, ExerciseMetric,
    ExerciseTargetPoint, check_targets, score_exercise_frame, target_value_at,
};

const DURATION_S: f64 = 10.0;

fn exercise(
    kind: ExerciseKind,
    metric: ExerciseMetric,
    (tolerance, tolerance_unit): (f64, ErrorUnit),
    targets: &[(f64, f64)],
) -> ExerciseDefinition {
    let targets: Vec<_> = targets
        .iter()
        .map(|&(time_s, value)| ExerciseTargetPoint { time_s, value })
        .collect();
    assert_eq!(check_targets(&targets, true, DURATION_S), Ok(()));
    ExerciseDefinition {
        id: "early-end".to_owned(),
        kind,
        metric,
        duration_s: DURATION_S,
        tolerance,
        targets,
        scoring_enabled: true,
        tolerance_unit,
    }
}

/// Rises from 200 to 300 Hz over the first 4 s of a 10 s exercise.
fn early_glide() -> ExerciseDefinition {
    exercise(
        ExerciseKind::PitchGlide,
        ExerciseMetric::PitchHz,
        (100.0, ErrorUnit::Cents),
        &[(0.0, 200.0), (4.0, 300.0)],
    )
}

/// A steady 1120 Hz resonance target, 120 Hz either side.
fn steady_resonance() -> ExerciseDefinition {
    exercise(
        ExerciseKind::ResonanceTarget,
        ExerciseMetric::FormantDispersionHz,
        (120.0, ErrorUnit::Hz),
        &[(0.0, 1120.0)],
    )
}

fn sung(timestamp_s: f64, f0_hz: f64) -> ExerciseFrame {
    ExerciseFrame {
        timestamp_s,
        voiced: true,
        f0_hz: Some(f0_hz),
        ..ExerciseFrame::default()
    }
}

#[test]
fn the_last_target_holds_until_the_exercise_ends() {
    let glide = early_glide();
    // Halfway up the 4 s rise: 200 + 100 / 2.
    assert_eq!(target_value_at(&glide, 2.0), Some(250.0));
    for timestamp_s in [4.0, 4.5, 7.0, 9.75] {
        assert_eq!(
            target_value_at(&glide, timestamp_s),
            Some(300.0),
            "{timestamp_s} s"
        );
    }
}

#[test]
fn the_next_pass_starts_after_the_full_duration() {
    let glide = early_glide();
    // 10 s is 0 s of the second pass, 12 s is 2 s of it and 17 s is 7 s of it.
    assert_eq!(target_value_at(&glide, 10.0), Some(200.0));
    assert_eq!(target_value_at(&glide, 12.0), Some(250.0));
    assert_eq!(target_value_at(&glide, 17.0), Some(300.0));
}

#[test]
fn a_single_target_holds_for_the_whole_exercise() {
    let steady = steady_resonance();
    for timestamp_s in [0.0, 5.0, 9.75, 10.0, 23.0] {
        assert_eq!(
            target_value_at(&steady, timestamp_s),
            Some(1120.0),
            "{timestamp_s} s"
        );
    }
}

#[test]
fn frames_after_the_last_target_are_scored_against_it() {
    let glide = early_glide();
    let on = score_exercise_frame(&glide, &sung(7.0, 300.0));
    assert_eq!(on.target_value, Some(300.0));
    assert_eq!(on.reasons, ["live_preview", "target_met"]);
    assert_eq!(
        (on.error, on.score, on.within_target),
        (Some(0.0), 1.0, true)
    );
    // Staying on the 200 Hz start is a fifth (about 702 cents) below 300 Hz, far outside
    // 100 cents.
    let stayed_low = score_exercise_frame(&glide, &sung(7.0, 200.0));
    assert_eq!(stayed_low.reasons, ["live_preview", "below_target"]);
    assert!(!stayed_low.within_target);
}

#[test]
fn an_error_equal_to_the_tolerance_is_still_on_target() {
    let steady = steady_resonance();
    let verdict = |formant_dispersion_hz| {
        let frame = ExerciseFrame {
            timestamp_s: 5.0,
            formant_dispersion_hz: Some(formant_dispersion_hz),
            ..ExerciseFrame::default()
        };
        let score = score_exercise_frame(&steady, &frame);
        (
            score.error,
            score.within_target,
            *score.reasons.last().unwrap(),
        )
    };
    // 1120 + 120 and 1120 - 120, then one more Hz each way.
    assert_eq!(verdict(1240.0), (Some(120.0), true, "target_met"));
    assert_eq!(verdict(1000.0), (Some(-120.0), true, "target_met"));
    assert_eq!(verdict(1241.0), (Some(121.0), false, "above_target"));
    assert_eq!(verdict(999.0), (Some(-121.0), false, "below_target"));
}
