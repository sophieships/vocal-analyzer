use vocal_core::voicing_gate::{VoicingGate, VoicingGateConfig};

const CONFIG: VoicingGateConfig = VoicingGateConfig {
    min_level_dbfs: -50.0,
    packet_duration_s: 0.020,
    sample_rate_hz: 16_000,
};
// -50 dBFS and -30 dBFS as linear RMS, and the 10 dB margin.
const ABSOLUTE: f64 = 0.003_162_277_660_168_379_4;
const CEILING: f64 = 0.031_622_776_601_683_79;
const MARGIN: f64 = 3.162_277_660_168_379_5;

/// A gate whose take-start seed ends at sample 1280 (80 ms at 16 kHz).
fn gate() -> VoicingGate {
    VoicingGate::new(CONFIG, 0.080).unwrap()
}

fn close(actual: f64, expected: f64) -> bool {
    (actual - expected).abs() <= 4.0 * f64::EPSILON * expected
}

#[test]
fn an_empty_room_history_gates_at_the_absolute_floor() {
    assert!(close(gate().min_voiced_rms(), ABSOLUTE));
}

#[test]
fn an_unvoiced_room_raises_the_gate_by_the_margin() {
    let mut gate = gate();
    gate.observe(0.004, false, 5_000);
    gate.observe(0.002, false, 5_320);
    assert!(close(gate.min_voiced_rms(), 0.002 * MARGIN));
}

#[test]
fn voiced_packets_after_the_seed_never_join_the_room() {
    let mut gate = gate();
    gate.observe(0.005, true, 1_281);
    assert!(close(gate.min_voiced_rms(), ABSOLUTE));
    gate.observe(0.005, true, 1_280);
    assert!(close(gate.min_voiced_rms(), 0.005 * MARGIN));
}

#[test]
fn the_adaptive_gate_stops_at_the_ceiling_and_never_below_the_floor() {
    let mut loud = gate();
    loud.observe(0.5, false, 5_000);
    assert!(close(loud.min_voiced_rms(), CEILING));
    let mut quiet = gate();
    quiet.observe(0.0002, false, 5_000);
    assert!(close(quiet.min_voiced_rms(), ABSOLUTE));
}

#[test]
fn digital_silence_does_not_anchor_the_floor() {
    let mut gate = gate();
    gate.observe(1e-5, false, 5_000);
    assert!(close(gate.min_voiced_rms(), ABSOLUTE));
}

#[test]
fn the_room_history_keeps_the_last_ten_seconds_of_packets() {
    let mut gate = gate();
    gate.observe(0.002, false, 5_000);
    // 500 packets of 20 ms fill the 10 s history and push the quiet one out.
    for packet in 0..500 {
        gate.observe(0.003, false, 6_000 + packet);
    }
    assert!(close(gate.min_voiced_rms(), 0.003 * MARGIN));
}
