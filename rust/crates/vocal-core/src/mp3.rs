//! Decode the same MPEG frames on both hosts, including any Xing/Info frame.
//! Praat skips 625 leading samples and only counts frames with trailing bytes.
//! Browser codecs instead apply different amounts of gapless playback trimming.

use crate::InvalidArgument;
use nanomp3_core::{__private::Header, Decoder, MAX_SAMPLES_PER_FRAME};

const DELAY: usize = 625;
pub const INVALID: InvalidArgument = InvalidArgument("Invalid MPEG audio data.");

/// Decode MPEG frames to mono PCM at their original sample rate.
///
/// # Errors
/// Rejects invalid or empty audio, sample rate changes and output that exceeds
/// the sample budget or available memory.
pub fn decode(mut bytes: &[u8], max_samples: usize) -> Result<(Vec<f32>, u32), InvalidArgument> {
    if let Some([b'I', b'D', b'3', _, _, _, size @ ..]) = bytes.first_chunk::<10>() {
        let size = size.iter().fold(0, |n, b| (n << 7) | usize::from(b & 127));
        bytes = bytes.get(10 + size..).ok_or(INVALID)?;
    }
    let mut decoder = Decoder::new();
    let mut frame = [0.0_f32; MAX_SAMPLES_PER_FRAME];
    let mut mono = Vec::new();
    let mut rate = 0;
    let mut skip = DELAY;
    let mut free_size = 0;
    while bytes.len() >= 4 {
        let header = Header::read(bytes);
        if !header.valid() {
            bytes = bytes.get(1..).ok_or(INVALID)?;
            continue;
        }
        // Bound the decoder to this frame so that a following tag, a discontinuity
        // or a switch to free format cannot make it skip the preceding audio.
        let size = header.frame_bytes(free_size);
        let input = if size == 0 {
            bytes
        } else {
            let end = size.checked_add(header.padding()).ok_or(INVALID)?;
            if end >= bytes.len() {
                break;
            }
            bytes.get(..end).ok_or(INVALID)?
        };
        let (used, result) = decoder.decode(input, &mut frame);
        if used == 0 || used > input.len() {
            return Err(INVALID);
        }
        bytes = bytes.get(used..).ok_or(INVALID)?;
        let Ok(info) = result else { continue };
        if info.bitrate == 0 && free_size == 0 {
            free_size = used.checked_sub(header.padding()).ok_or(INVALID)?;
        }
        if rate != 0 && rate != info.sample_rate {
            return Err(INVALID);
        }
        rate = info.sample_rate;
        let channels = usize::from(info.channels.num());
        let decoded = info.samples_produced.checked_mul(channels).ok_or(INVALID)?;
        let samples = frame.get(..decoded).ok_or(INVALID)?.chunks_exact(channels);
        let start = skip.min(samples.len());
        skip -= start;
        let count = samples.len() - start;
        if count > max_samples - mono.len() {
            return Err(InvalidArgument("Decoded MP3 exceeds the sample budget."));
        }
        mono.try_reserve(count)
            .map_err(|_| InvalidArgument("Out of memory decoding MP3."))?;
        for sample in samples.skip(start) {
            mono.push(sample.iter().sum::<f32>() / channels as f32);
        }
    }
    if mono.is_empty() {
        return Err(INVALID);
    }
    Ok((mono, rate))
}
