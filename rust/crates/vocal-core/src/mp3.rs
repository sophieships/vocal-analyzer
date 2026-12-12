//! Decode the same MPEG frames on both hosts, including any Xing/Info frame.
//! Praat skips 625 leading samples and only counts frames with trailing bytes.
//! Browser codecs instead apply different amounts of gapless playback trimming.

use crate::InvalidArgument;
use nanomp3_core::{__private::Header, Decoder, MAX_SAMPLES_PER_FRAME};

const DELAY: usize = 625;
pub const INVALID: InvalidArgument = InvalidArgument("Invalid MPEG audio data.");

pub fn decode(mut bytes: &[u8], max_samples: usize) -> Result<(Vec<f32>, u32), InvalidArgument> {
    if bytes.starts_with(b"ID3") && bytes.len() >= 10 {
        let size = bytes[6..10]
            .iter()
            .fold(0, |n, b| (n << 7) | usize::from(b & 127));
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
            bytes = &bytes[1..];
            continue;
        }
        // Bound the decoder to this frame so that a following tag, a discontinuity
        // or a switch to free format cannot make it skip the preceding audio.
        let size = header.frame_bytes(free_size);
        let input = if size == 0 {
            bytes
        } else {
            let end = size + header.padding();
            if end >= bytes.len() {
                break;
            }
            &bytes[..end]
        };
        let (used, result) = decoder.decode(input, &mut frame);
        if used == 0 {
            return Err(INVALID);
        }
        bytes = &bytes[used..];
        let Ok(info) = result else { continue };
        if info.bitrate == 0 && free_size == 0 {
            free_size = used - header.padding();
        }
        if rate != 0 && rate != info.sample_rate {
            return Err(INVALID);
        }
        rate = info.sample_rate;
        let channels = usize::from(info.channels.num());
        let start = skip.min(info.samples_produced);
        skip -= start;
        if mono.len() + info.samples_produced - start > max_samples {
            return Err(InvalidArgument("Decoded MP3 exceeds the sample budget."));
        }
        mono.try_reserve(info.samples_produced - start)
            .map_err(|_| InvalidArgument("Out of memory decoding MP3."))?;
        for sample in
            frame[start * channels..info.samples_produced * channels].chunks_exact(channels)
        {
            mono.push(sample.iter().sum::<f32>() / channels as f32);
        }
    }
    if mono.is_empty() {
        return Err(INVALID);
    }
    Ok((mono, rate))
}
