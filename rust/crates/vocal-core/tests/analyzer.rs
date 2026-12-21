use vocal_core::analyzer::StreamingAnalyzer;
use vocal_core::config::AnalyzerConfig;
use vocal_core::packet::Packet;

const RATE: u32 = 16_000;

fn analyzer() -> StreamingAnalyzer {
    let config = AnalyzerConfig::from_json(
        r#"{"schema_version": "realtime-config-v1", "enabled_metrics":
            ["levels", "pitch", "rolling_pitch", "sibilants", "quality", "resonance"]}"#,
    )
    .unwrap();
    StreamingAnalyzer::new(config).unwrap()
}

fn sine(frequency_hz: f64, seconds: f64) -> Vec<f32> {
    let count = (seconds * f64::from(RATE)) as usize;
    (0..count)
        .map(|n| {
            let phase = std::f64::consts::TAU * frequency_hz * n as f64 / f64::from(RATE);
            (0.5 * libm::sin(phase)) as f32
        })
        .collect()
}

/// Feed `samples` in 20 ms chunks from `start_s`, with a clock that never moves.
fn feed(live: &mut StreamingAnalyzer, samples: &[f32], start_s: f64) -> Vec<Packet> {
    let mut packets = Vec::new();
    for (index, chunk) in samples.chunks(320).enumerate() {
        let timestamp_s = start_s + index as f64 * 0.02;
        packets.extend(
            live.accept_samples(chunk, RATE, timestamp_s, &mut || 0.0)
                .unwrap(),
        );
    }
    packets
}

#[test]
fn packet_indexes_keep_the_full_unsigned_range_on_the_wire() {
    let mut packet = feed(&mut analyzer(), &[0.0; 320], 0.0).remove(0);
    packet.packet_index = u64::MAX;
    let wire = packet.to_wire();
    assert_eq!(
        wire.get("packet_index").unwrap().dump(false).unwrap(),
        "18446744073709551615"
    );
}

#[test]
fn an_empty_chunk_produces_no_packet_and_moves_nothing() {
    let mut live = analyzer();
    assert!(
        live.accept_samples(&[], RATE, 0.0, &mut || 0.0)
            .unwrap()
            .is_empty()
    );
    let packets = feed(&mut live, &sine(200.0, 0.02), 0.0);
    assert_eq!(packets.len(), 1);
    assert_eq!(packets[0].packet_index, 0);
}

#[test]
fn a_chunk_shorter_than_a_hop_opens_a_packet_on_what_has_arrived() {
    let mut live = analyzer();
    let samples = sine(200.0, 0.02);
    let first = live
        .accept_samples(&samples[..100], RATE, 0.0, &mut || 0.0)
        .unwrap();
    assert_eq!(first.len(), 1);
    // The first boundary is sample 0, so the packet reads the 100 samples present.
    assert_eq!(first[0].input.sample_count, 100);
    assert_eq!(first[0].input.duration_s, 0.00625);
    let rest = live
        .accept_samples(&samples[100..], RATE, 0.00625, &mut || 0.0)
        .unwrap();
    assert!(rest.is_empty());
    let next = live
        .accept_samples(&samples[..1], RATE, 0.02, &mut || 0.0)
        .unwrap();
    assert_eq!(next[0].packet_index, 1);
    assert_eq!(next[0].timestamp_s, 0.02);
}

#[test]
fn the_first_packet_is_warming_up_and_takes_its_latency_from_the_clock() {
    let mut live = analyzer();
    let mut readings = [5.0, 7.25].into_iter();
    let packets = live
        .accept_samples(&sine(200.0, 0.02), RATE, 1.5, &mut || {
            readings.next().unwrap()
        })
        .unwrap();
    let packet = &packets[0];
    assert_eq!((packet.packet_index, packet.timestamp_s), (0, 1.5));
    assert_eq!(packet.input.sample_count, 320);
    // 20 ms is below the 80 ms quality window and the 120 ms resonance window.
    let quality = packet.quality.as_ref().unwrap();
    assert_eq!(
        (quality.confidence, quality.reasons),
        ("unavailable", &["warming_up"][..])
    );
    assert_eq!(packet.resonance.as_ref().unwrap().reasons, ["warming_up"]);
    assert_eq!(packet.status.analysis_latency_ms, 2.25);
    assert_eq!(packet.status.reasons, Vec::<&str>::new());
}

#[test]
fn an_octave_jump_after_silence_uses_the_new_note() {
    for gap in [1600, 8000] {
        let mut signal = sine(200.0, 0.4);
        signal.extend(vec![0.0; gap]);
        signal.extend(sine(400.0, 0.3));
        let packets = feed(&mut analyzer(), &signal, 0.0);
        let settled = &packets.last().unwrap().frame;
        assert!((settled.f0_hz.unwrap() - 400.0).abs() < 1.0);
        assert!(!settled.reasons.contains(&"pitch_ambiguous"));
    }
}

#[test]
fn non_finite_samples_are_rejected_before_any_state_changes() {
    let mut live = analyzer();
    let error = live
        .accept_samples(&[0.1, f32::NAN], RATE, 0.0, &mut || 0.0)
        .unwrap_err();
    assert_eq!(error.0, "samples must be finite");
    let packets = feed(&mut live, &sine(200.0, 0.02), 0.0);
    assert_eq!(packets[0].packet_index, 0);
    assert_eq!(packets[0].input.sample_count, 320);
}

#[test]
fn a_chunk_at_another_rate_is_rejected() {
    let mut live = analyzer();
    let error = live
        .accept_samples(&[0.0; 441], 44_100, 0.0, &mut || 0.0)
        .unwrap_err();
    assert_eq!(
        error.0,
        "sample_rate_hz must match RealtimeConfig.sample_rate_hz"
    );
}
