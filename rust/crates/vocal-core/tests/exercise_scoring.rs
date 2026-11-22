use vocal_core::InvalidArgument;
use vocal_core::exercise_scoring::{
    ErrorUnit, ExerciseDefinition, ExerciseFrame, ExerciseKind, ExerciseMetric,
    ExerciseTargetPoint, check_targets, score_exercise_frame, target_value_at,
};

fn points(values: &[(f64, f64)]) -> Vec<ExerciseTargetPoint> {
    values
        .iter()
        .map(|&(time_s, value)| ExerciseTargetPoint { time_s, value })
        .collect()
}

fn pitch(kind: ExerciseKind, tolerance: f64, targets: &[(f64, f64)]) -> ExerciseDefinition {
    ExerciseDefinition {
        id: "drill".to_owned(),
        kind,
        metric: ExerciseMetric::PitchHz,
        duration_s: 2.0,
        tolerance,
        targets: points(targets),
        scoring_enabled: true,
        tolerance_unit: ErrorUnit::Cents,
    }
}

fn resonance(scoring_enabled: bool) -> ExerciseDefinition {
    ExerciseDefinition {
        id: "resonance".to_owned(),
        kind: ExerciseKind::ResonanceTarget,
        metric: ExerciseMetric::FormantDispersionHz,
        duration_s: 10.0,
        tolerance: 120.0,
        targets: points(&[(0.0, 1120.0), (10.0, 1120.0)]),
        scoring_enabled,
        tolerance_unit: ErrorUnit::Hz,
    }
}

fn voiced(timestamp_s: f64, f0_hz: f64) -> ExerciseFrame {
    ExerciseFrame {
        timestamp_s,
        voiced: true,
        f0_hz: Some(f0_hz),
        ..ExerciseFrame::default()
    }
}

#[test]
fn the_target_interpolates_and_loops() {
    let glide = pitch(
        ExerciseKind::PitchGlide,
        100.0,
        &[(0.0, 100.0), (2.0, 200.0)],
    );
    assert_eq!(target_value_at(&glide, 1.0), Some(150.0));
    // The end of a pass is the start of the next: 2.0 % 2.0 is 0.0.
    assert_eq!(target_value_at(&glide, 2.0), Some(100.0));
    assert_eq!(target_value_at(&glide, 3.0), Some(150.0));
    assert_eq!(target_value_at(&glide, 4.0), Some(100.0));
    // Python's -0.5 % 2.0 is 1.5.
    assert_eq!(target_value_at(&glide, -0.5), Some(175.0));
}

#[test]
fn an_unscored_exercise_without_targets_has_no_target_value() {
    let free = ExerciseDefinition {
        targets: Vec::new(),
        ..resonance(false)
    };
    assert_eq!(target_value_at(&free, 0.5), None);
    let frame = ExerciseFrame {
        timestamp_s: 0.5,
        formant_dispersion_hz: Some(1170.0),
        ..ExerciseFrame::default()
    };
    let score = score_exercise_frame(&free, &frame);
    assert_eq!(score.target_value, None);
    assert_eq!(
        score.reasons,
        [
            "live_preview",
            "experimental_resonance",
            "uncalibrated_estimator"
        ]
    );
}

#[test]
fn an_unscored_moving_pitch_exercise_without_targets_has_no_separation_policy() {
    let glide = ExerciseDefinition {
        scoring_enabled: false,
        ..pitch(ExerciseKind::PitchGlide, 100.0, &[])
    };
    assert_eq!(glide.separation_policy(), None);
}

#[test]
fn a_scored_exercise_needs_targets() {
    let points = points(&[(0.0, 200.0), (2.0, 300.0)]);
    assert_eq!(check_targets(&points, true, 2.0), Ok(()));
    assert_eq!(check_targets(&[], false, 2.0), Ok(()));
    assert_eq!(
        check_targets(&[], true, 2.0),
        Err(InvalidArgument("a scored exercise needs targets"))
    );
    assert_eq!(
        check_targets(&points[1..], false, 2.0),
        Err(InvalidArgument("first target must start at 0.0s"))
    );
    assert_eq!(
        check_targets(&points, false, 1.5),
        Err(InvalidArgument("target times must not exceed duration_s"))
    );
}

#[test]
fn a_zero_span_takes_the_later_target() {
    let step = pitch(
        ExerciseKind::PitchStair,
        100.0,
        &[(0.0, 100.0), (0.0, 300.0), (2.0, 200.0)],
    );
    assert_eq!(target_value_at(&step, 0.0), Some(300.0));
}

#[test]
fn cents_verdicts_follow_the_tolerance() {
    let hold = pitch(
        ExerciseKind::ConstantPitch,
        100.0,
        &[(0.0, 100.0), (2.0, 100.0)],
    );
    let on = score_exercise_frame(&hold, &voiced(0.5, 100.0));
    assert_eq!(on.reasons, ["live_preview", "target_met"]);
    assert_eq!(
        (on.error, on.score, on.within_target),
        (Some(0.0), 1.0, true)
    );
    let octave_up = score_exercise_frame(&hold, &voiced(0.5, 200.0));
    assert_eq!(octave_up.reasons, ["live_preview", "above_target"]);
    assert_eq!((octave_up.error, octave_up.score), (Some(1200.0), 0.0));
    let octave_down = score_exercise_frame(&hold, &voiced(0.5, 50.0));
    assert_eq!(octave_down.reasons, ["live_preview", "below_target"]);
    assert_eq!(octave_down.error_unit, "cents");
    assert_eq!(octave_down.reason, None);
}

#[test]
fn hz_scores_fall_linearly_to_twice_the_tolerance() {
    let frame = ExerciseFrame {
        timestamp_s: 0.5,
        formant_dispersion_hz: Some(1170.0),
        ..ExerciseFrame::default()
    };
    let score = score_exercise_frame(&resonance(true), &frame);
    assert_eq!(
        score.reasons,
        ["live_preview", "experimental_resonance", "target_met"]
    );
    assert_eq!(score.error, Some(50.0));
    // 1 - 50 / 240.
    assert_eq!(score.score, 1.0 - 50.0 / 240.0);
    assert_eq!(score.metric, "formant_dispersion_hz");
}

#[test]
fn unscored_branches_keep_the_reference_order() {
    let hold = pitch(
        ExerciseKind::ConstantPitch,
        100.0,
        &[(0.0, 180.0), (2.0, 180.0)],
    );
    let silent_conflict = ExerciseFrame {
        voiced: false,
        pitch_ambiguous: true,
        ..voiced(0.5, 180.0)
    };
    let last = |exercise: &ExerciseDefinition, frame: &ExerciseFrame| {
        let score = score_exercise_frame(exercise, frame);
        assert_eq!(
            (score.observed_value, score.error, score.score),
            (None, None, 0.0)
        );
        *score.reasons.last().unwrap()
    };
    assert_eq!(last(&hold, &silent_conflict), "unvoiced");
    let conflict = ExerciseFrame {
        pitch_ambiguous: true,
        ..voiced(0.5, 180.0)
    };
    assert_eq!(last(&hold, &conflict), "pitch_ambiguous");
    assert_eq!(last(&hold, &voiced(0.5, f64::NAN)), "missing_metric");
    assert_eq!(last(&hold, &voiced(0.5, 0.0)), "missing_metric");
    let disabled = resonance(false);
    assert_eq!(
        last(&disabled, &voiced(0.5, 180.0)),
        "uncalibrated_estimator"
    );
    assert_eq!(last(&resonance(true), &silent_conflict), "missing_metric");
}

#[test]
fn separation_policies_follow_the_target_span() {
    let wide = [(0.0, 150.0), (1.0, 220.0), (2.0, 150.0)];
    let narrow = [(0.0, 168.0), (1.0, 192.0), (2.0, 168.0)];
    let policy = |kind, targets: &[(f64, f64)]| pitch(kind, 155.0, targets).separation_policy();
    assert_eq!(policy(ExerciseKind::PitchStair, &wide), Some("scored"));
    assert_eq!(
        policy(ExerciseKind::Intonation, &narrow),
        Some("unscored-narrow-span")
    );
    assert_eq!(policy(ExerciseKind::PhraseRead, &wide), Some("band-only"));
    assert_eq!(policy(ExerciseKind::ConstantPitch, &narrow), None);

    let phrase = pitch(ExerciseKind::PhraseRead, 155.0, &wide);
    let score = score_exercise_frame(&phrase, &voiced(0.5, 180.0));
    assert_eq!(score.reason, Some("scored on the target band"));
    assert_eq!(score.observed_value, Some(180.0));
    assert_eq!((score.error, score.within_target), (None, false));
    assert_eq!(score.reasons, ["live_preview"]);
}

#[test]
fn names_round_trip_to_the_reference_literals() {
    for kind in ExerciseKind::ALL {
        assert_eq!(ExerciseKind::from_name(kind.as_str()), Ok(kind));
    }
    assert!(ExerciseKind::from_name("karaoke").is_err());
    assert_eq!(
        ExerciseMetric::from_name("formant_dispersion_hz"),
        Ok(ExerciseMetric::FormantDispersionHz)
    );
    assert_eq!(ErrorUnit::from_name("cents"), Ok(ErrorUnit::Cents));
}
