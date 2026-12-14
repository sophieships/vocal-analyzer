//! Streaming benchmark for the same-note drill. Run paired_vowels RATE HISTORY
//! with 1 or 9 frames of harmonic history. Each request gives two little-endian
//! u32 sample counts, then mono little-endian f64 samples of A followed by B.
//! Each line reports the provisional shifts and the result after both tails.
mod decision;
mod envelope;
mod source;
mod stream;
mod timing;

#[cfg(target_arch = "wasm32")]
#[path = "../../../vocal-core-wasm/src/allocations.rs"]
mod allocations;
#[cfg(target_arch = "wasm32")]
mod worker;

#[cfg(target_arch = "wasm32")]
fn main() {}

#[cfg(not(target_arch = "wasm32"))]
use std::io::{self, BufRead, Read};
#[cfg(not(target_arch = "wasm32"))]
use std::time::Instant;
use vocal_core::json::{Json, object};
#[cfg(not(target_arch = "wasm32"))]
use vocal_core::memo::{Caches, with_caches};

const STEP: f64 = 0.005;
const MAX_SECONDS: usize = 30;

fn shift(column: usize) -> f64 {
    (column as f64 - 28.0) * STEP
}

struct Frame {
    pitch: Option<f64>,
    spectrum: Option<[f64; 161]>,
}

struct Reading {
    matched: usize,
    fresh: bool,
    estimate: Result<f64, &'static str>,
}

impl Reading {
    fn wire(self, ms: Option<usize>) -> Json {
        object([
            ("ms", ms.map_or(Json::Null, |n| Json::Int(n as i64))),
            ("matched", Json::Int(self.matched as i64)),
            ("fresh", ms.map_or(Json::Null, |_| Json::Bool(self.fresh))),
            (
                "reason",
                Json::Str(self.estimate.err().unwrap_or("ok").into()),
            ),
            ("log_shift", self.estimate.map_or(Json::Null, Json::Float)),
        ])
    }
}

#[cfg(not(target_arch = "wasm32"))]
fn replay(input: &mut impl Read, counts: [u32; 2], rate: u32, history: usize) -> io::Result<Json> {
    if counts
        .iter()
        .any(|&n| n as usize > MAX_SECONDS * rate as usize)
    {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "hold exceeds 30 seconds",
        ));
    }
    let hop = rate as usize / 50;
    let mut bytes = vec![0; hop * 8];
    let mut pcm = Vec::with_capacity(hop);
    let mut times = Vec::new();
    let mut feed = |count: u32, push: &mut dyn FnMut(&[f64])| -> io::Result<()> {
        for start in (0..count as usize).step_by(hop) {
            let n = hop.min(count as usize - start);
            let packet = &mut bytes[..8 * n];
            input.read_exact(packet)?;
            pcm.clear();
            pcm.extend(
                packet
                    .as_chunks::<8>()
                    .0
                    .iter()
                    .map(|&x| f64::from_le_bytes(x)),
            );
            let before = Instant::now();
            push(&pcm);
            times.push(Json::Int(before.elapsed().as_micros() as i64));
        }
        Ok(())
    };

    let mut first = stream::Hold::new(rate, history);
    feed(counts[0], &mut |samples| {
        first.push(samples);
    })?;
    let before = Instant::now();
    let mut trial = first.start_second();
    let first_us = before.elapsed().as_micros() as i64;

    let mut updates = Vec::new();
    feed(counts[1], &mut |samples| {
        if let Some((ms, result)) = trial.push(samples) {
            updates.push(result.wire(Some(ms)));
        }
    })?;
    let before = Instant::now();
    let result = trial.finish();
    let second_us = before.elapsed().as_micros() as i64;
    Ok(object([
        ("updates", Json::Array(updates)),
        ("final", result.wire(None)),
        ("hop_us", Json::Array(times)),
        (
            "finish_us",
            Json::Array(vec![Json::Int(first_us), Json::Int(second_us)]),
        ),
    ]))
}

#[cfg(not(target_arch = "wasm32"))]
fn main() -> io::Result<()> {
    let mut args = std::env::args().skip(1);
    let rate: u32 = args.next().unwrap().parse().unwrap();
    let history = args.next().unwrap().parse().unwrap();
    if !(16_000..=192_000).contains(&rate) || !rate.is_multiple_of(100) || !matches!(history, 1 | 9)
    {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "invalid sample rate or history",
        ));
    }
    let mut input = io::stdin().lock();
    let mut caches = Caches::default();
    while !input.fill_buf()?.is_empty() {
        let mut sizes = [0; 8];
        input.read_exact(&mut sizes)?;
        let counts = [0, 4].map(|i| u32::from_le_bytes(sizes[i..i + 4].try_into().unwrap()));
        let result = with_caches(&mut caches, || replay(&mut input, counts, rate, history))?;
        println!("{}", result.dump(false).unwrap());
    }
    Ok(())
}
