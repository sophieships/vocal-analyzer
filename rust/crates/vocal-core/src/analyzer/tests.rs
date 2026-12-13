use super::*;

#[test]
fn rejects_zero_hop_before_sizing_the_pitch_clock() {
    let mut config =
        AnalyzerConfig::from_json(r#"{"schema_version":"realtime-config-v1"}"#).unwrap();
    config.packet_duration_s = 0.0;
    assert_eq!(
        StreamingAnalyzer::new(config).unwrap_err().0,
        "hop_duration_s must be positive"
    );
}

#[test]
fn pitch_centers_are_relative_to_capture_and_levels_remain_current() {
    let config = AnalyzerConfig::from_json(
        r#"{"schema_version": "realtime-config-v1", "sample_rate_hz": 16000,
            "enabled_metrics": ["levels", "pitch", "rolling_pitch"]}"#,
    )
    .unwrap();
    let mut live = StreamingAnalyzer::new(config).unwrap();
    let mut audio: Vec<f32> = (0..1600)
        .map(|i| (0.4 * libm::sin(core::f64::consts::TAU * 180.0 * i as f64 / 16000.0)) as f32)
        .collect();
    audio.resize(3200, 0.0);
    let packets = live
        .accept_samples(&audio, 16000, 2.0, &mut || 0.0)
        .unwrap();
    assert!(
        packets[..7]
            .iter()
            .all(|p| !p.frame.voiced && p.frame.reasons.contains(&"warming_up"))
    );
    let first = &packets[7];
    assert!(first.input.is_silence);
    assert_eq!(first.timestamp_s, 2.14);
    assert!((first.frame.timestamp_s - 2.035).abs() < 1e-12);
    assert!((first.frame.f0_hz.unwrap() - 180.0).abs() < 1.0);
    assert_eq!(first.frame.confidence, "high");
    assert_eq!(
        packets[8].rolling.as_ref().unwrap().percentage_voiced,
        Some(1.0)
    );
}
