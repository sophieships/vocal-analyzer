//! PCM decoding and transport status for realtime hosts.
//!
//! Port of `src/vocal_analyzer/realtime/transport.py`. The downmix is NumPy's
//! `reshape(-1, channel_count).mean(axis=1)` on float32: the channels summed in float32 in
//! order from `+0.0` (so two `-0.0` channels mix to `+0.0`, as NumPy's do), the sum
//! divided by the channel count in float64 (NumPy divides by an `intp` count), and the
//! quotient cast to float32.

use crate::InvalidArgument;

/// `decode_float32_pcm`: interleaved little-endian float32 PCM, downmixed to mono.
///
/// # Errors
/// Rejects empty frames, incomplete samples or channel groups, and non-finite input.
pub fn decode_float32_pcm(frame: &[u8], channel_count: usize) -> Result<Vec<f32>, InvalidArgument> {
    if frame.is_empty() {
        return Err(InvalidArgument("audio frame must not be empty"));
    }
    if !frame.len().is_multiple_of(4) {
        return Err(InvalidArgument(
            "audio frame must contain little-endian float32 PCM samples",
        ));
    }
    let interleaved: Vec<f32> = frame
        .as_chunks::<4>()
        .0
        .iter()
        .map(|bytes| f32::from_le_bytes(*bytes))
        .collect();
    if !interleaved.iter().all(|sample| sample.is_finite()) {
        return Err(InvalidArgument("audio frame samples must be finite"));
    }
    if channel_count <= 1 {
        return Ok(interleaved);
    }
    if !interleaved.len().is_multiple_of(channel_count) {
        return Err(InvalidArgument(
            "audio frame sample count must align to channel_count",
        ));
    }
    Ok(interleaved
        .chunks_exact(channel_count)
        .map(|frame| {
            let sum = frame.iter().fold(0.0_f32, |total, sample| total + sample);
            (f64::from(sum) / channel_count as f64) as f32
        })
        .collect())
}

/// `status_reasons`: the transport reasons a packet's status gains from its queue state.
pub fn status_reasons<'a>(
    existing: &[&'a str],
    queue_depth: i64,
    dropped_packets: i64,
) -> Vec<&'a str> {
    let mut reasons = existing.to_vec();
    if queue_depth > 0 && !reasons.contains(&"queue_backpressure") {
        reasons.push("queue_backpressure");
    }
    if dropped_packets > 0 && !reasons.contains(&"dropped_packets") {
        reasons.push("dropped_packets");
    }
    reasons
}
