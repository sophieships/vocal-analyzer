//! Usage: speech_scale SAMPLE_RATE FRAME_COUNT < input
//! Input is three little-endian f64 arrays: frame centers in seconds, F0 in Hz,
//! then the preprocessed mono recording. The first two arrays have FRAME_COUNT entries.
use std::io::{self, Read};
use vocal_core::json::{Json, object};
use vocal_core::resonance_scale_batch::{Estimate, measure_bands};

fn result(estimate: Estimate) -> Json {
    match estimate {
        Estimate::Measured(fields) => object(fields.map(|(name, v)| (name, Json::Float(v)))),
        Estimate::Withheld(reason) => object([("withheld", Json::Str(reason.to_owned()))]),
    }
}

fn main() {
    let mut args = std::env::args().skip(1);
    let rate: u32 = args.next().unwrap().parse().unwrap();
    let frames: usize = args.next().unwrap().parse().unwrap();
    let mut bytes = Vec::new();
    io::stdin().read_to_end(&mut bytes).unwrap();
    let (words, extra) = bytes.as_chunks::<8>();
    assert!(extra.is_empty());
    let input: Vec<_> = words.iter().map(|&word| f64::from_le_bytes(word)).collect();
    let (times, rest) = input.split_at(frames);
    let (pitch, samples) = rest.split_at(frames);
    let [baseline, low] = measure_bands(samples, rate, times, pitch).unwrap();
    let report = object([("baseline", result(baseline)), ("low_band", result(low))]);
    println!("{}", report.dump(false).unwrap());
}
