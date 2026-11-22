use vocal_core::transport::{decode_float32_pcm, status_reasons};

fn bytes(samples: &[f32]) -> Vec<u8> {
    samples.iter().flat_map(|s| s.to_le_bytes()).collect()
}

#[test]
fn stereo_is_the_mean_of_its_channels() {
    let mono = decode_float32_pcm(&bytes(&[0.5, 0.25, -1.0, 1.0, -0.0, -0.0]), 2).unwrap();
    assert_eq!(mono, [0.375, 0.0, 0.0]);
    // Two negative zeros mix to a positive zero, as NumPy's float32 mean does.
    assert!(mono[2].is_sign_positive());
}

#[test]
fn mono_is_copied() {
    let samples = [0.1, -0.2, 0.3];
    assert_eq!(decode_float32_pcm(&bytes(&samples), 1).unwrap(), samples);
}

#[test]
fn malformed_frames_are_rejected() {
    let error = |frame: &[u8], channels| decode_float32_pcm(frame, channels).unwrap_err().0;
    assert_eq!(error(&[], 1), "audio frame must not be empty");
    assert_eq!(
        error(&[0, 0, 0], 1),
        "audio frame must contain little-endian float32 PCM samples"
    );
    assert_eq!(
        error(&bytes(&[f32::NAN]), 1),
        "audio frame samples must be finite"
    );
    assert_eq!(
        error(&bytes(&[0.0, 0.0, 0.0]), 2),
        "audio frame sample count must align to channel_count"
    );
}

#[test]
fn queue_state_adds_each_reason_once() {
    assert_eq!(status_reasons(&["live_preview"], 0, 0), ["live_preview"]);
    assert_eq!(
        status_reasons(&["dropped_packets"], 2, 1),
        ["dropped_packets", "queue_backpressure"]
    );
}
