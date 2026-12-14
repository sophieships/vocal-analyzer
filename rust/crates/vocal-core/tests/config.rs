use vocal_core::config::AnalyzerConfig;
use vocal_core::json::{Json, object};

#[test]
fn a_bare_schema_takes_every_default() {
    let config = AnalyzerConfig::from_json(r#"{"schema_version": "realtime-config-v1"}"#).unwrap();
    assert_eq!(config.sample_rate_hz, 16_000);
    assert_eq!(config.channel_count, 1);
    assert_eq!(config.pitch_floor_hz, 75.0);
    assert_eq!(config.pitch_ceiling_hz, 600.0);
    assert_eq!(config.min_level_dbfs, -50.0);
    assert_eq!(
        config.enabled_metrics,
        ["levels", "pitch", "rolling_pitch", "sibilants", "quality"]
    );
    assert!(!config.enabled("resonance"));
    assert_eq!(config.rolling_window_s, 2.0);
    assert_eq!(config.packet_duration_s, 0.02);
    assert_eq!(config.exercise, None);
}

#[test]
fn numbers_normalize_to_python_floats() {
    let text = r#"{"schema_version": "realtime-config-v1", "pitch_floor_hz": 80,
        "min_level_dbfs": -0.0, "enabled_metrics": ["pitch", "pitch"]}"#;
    let config = AnalyzerConfig::from_json(text).unwrap();
    assert_eq!(
        config.to_wire().dump(true).unwrap(),
        concat!(
            r#"{"schema_version": "realtime-config-v1", "sample_rate_hz": 16000, "#,
            r#""channel_count": 1, "pitch_floor_hz": 80.0, "pitch_ceiling_hz": 600.0, "#,
            r#""min_level_dbfs": 0.0, "enabled_metrics": ["pitch", "pitch"], "#,
            r#""rolling_window_s": 2.0, "packet_duration_s": 0.02, "exercise": null}"#
        )
    );
}

#[test]
fn malformed_integer_in_a_direct_wire_value_names_the_field() {
    let wire = object([
        ("schema_version", Json::Str("realtime-config-v1".into())),
        ("pitch_floor_hz", Json::BigInt("invalid".into())),
    ]);
    assert_eq!(
        AnalyzerConfig::from_wire(&wire).unwrap_err().0,
        "RealtimeConfig field 'pitch_floor_hz': pitch_floor_hz must be numeric"
    );
}

#[test]
fn checks_run_in_the_reference_order() {
    let error = |text: &str| AnalyzerConfig::from_json(text).unwrap_err().0;
    assert_eq!(
        error(r#"{"b": 1, "a": 2}"#),
        "RealtimeConfig contains unsupported keys: a, b"
    );
    assert_eq!(error("{}"), "RealtimeConfig requires 'schema_version'");
    // The type of a later key is checked before the value of the schema.
    assert_eq!(
        error(r#"{"schema_version": "v0", "channel_count": true}"#),
        "RealtimeConfig field 'channel_count' must be an integer"
    );
    assert_eq!(
        error(
            r#"{"schema_version": "realtime-config-v1", "packet_duration_s": 0.5, "rolling_window_s": 0.25}"#
        ),
        "packet_duration_s must not exceed rolling_window_s"
    );
}
