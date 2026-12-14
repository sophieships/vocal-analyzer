//! Shared saved-analysis operations. Missing measurements use NaN at the numeric ABI.
pub mod formants;
pub mod pitch;
pub mod quality;
pub mod vowels;

use crate::InvalidArgument;
use crate::numeric::{mean, median, percentile, std, sum};
use crate::resampling::{RESONANCE_ANALYSIS_RATE_HZ as TARGET, SavedSignal};
use crate::rounding::python_round as round;

type Output = Result<Vec<f64>, InvalidArgument>;

fn one(x: f64) -> f64 {
    round(x, 1)
}

fn near(times: &[f64], t: f64, limit: f64) -> bool {
    let i = times.partition_point(|&x| x < t);
    times[i.saturating_sub(1)..]
        .iter()
        .take(2)
        .any(|&x| (x - t).abs() <= limit)
}

#[derive(Debug)]
pub struct Preprocess {
    signal: SavedSignal,
    output: Vec<f64>,
    short: bool,
    downsample: bool,
}

/// No output means reuse the host's PCM. Retain only the resampled signal.
pub fn preprocess_saved_audio(
    total: usize,
    rate: u32,
    preprocess: bool,
    minimum_s: f64,
) -> Result<Preprocess, InvalidArgument> {
    if total == 0 {
        return Err(InvalidArgument(
            "Recording is empty and cannot be analyzed.",
        ));
    }
    if rate == 0 || rate > 1_000_000 {
        return Err(InvalidArgument("invalid sample rate"));
    }
    let downsample = preprocess && rate > TARGET;
    let mut signal = SavedSignal::new(total, rate, TARGET)?;
    let mut output = Vec::new();
    if downsample {
        signal.plan_downsampling();
        output
            .try_reserve_exact(signal.len)
            .map_err(|_| InvalidArgument("insufficient memory for audio"))?;
    }
    Ok(Preprocess {
        signal,
        output,
        short: total as f64 / f64::from(rate) < minimum_s,
        downsample,
    })
}

impl Preprocess {
    pub fn input(&self) -> Option<std::ops::Range<usize>> {
        self.signal.input()
    }
    pub fn append(&mut self, x: &[f64]) -> Result<(), InvalidArgument> {
        let b = self.signal.take(x).map_err(|_| {
            InvalidArgument("Recording contains non-finite sample values and cannot be analyzed.")
        })?;
        if self.downsample {
            b.downsample(&mut self.output, &self.signal)?;
        }
        Ok(())
    }
    pub fn finish(self) -> Output {
        if self.short {
            return Err(InvalidArgument("Recording is too short"));
        }
        Ok(self.output)
    }
}

fn rows<const N: usize>(x: &[f64]) -> Result<&[[f64; N]], InvalidArgument> {
    let (r, tail) = x.as_chunks();
    if !tail.is_empty() {
        return Err(InvalidArgument("incomplete saved frame"));
    }
    Ok(r)
}

pub fn measure(name: &str, x: &[f64], y: &[f64], args: &[f64]) -> Output {
    Ok(match (name, args) {
        ("quartiles", []) => return percentile(x, &[25., 75.]),
        ("pitch_summary", []) => return pitch::summarize_pitch_frame_track(x, y),
        ("clipping", [rate]) => vec![quality::estimate_clipping_fraction(x, *rate)],
        ("clipping", [rate, lo, hi]) => {
            let &[state] = rows::<4>(y)? else {
                return Err(InvalidArgument("invalid rail state"));
            };
            quality::clipping_block(x, *rate, [*lo, *hi], state.map(|v| v as usize))
                .map(|v| v as f64)
                .to_vec()
        }
        ("levels", [rate]) => return quality::estimate_snr_and_levels(x, y, *rate),
        ("ceilings", []) => formants::CEILINGS_HZ.to_vec(),
        ("corridor", [order]) => formants::corridor(rows(x)?, *order),
        ("medians", [ceiling]) => formants::medians(rows(x)?, *ceiling),
        ("dispersion", []) => vec![formants::dispersion(x)?],
        ("vtl", [d, cap]) if *d > 0. => {
            let cm = round(17500. / d, 2);
            vec![if cm <= *cap { *d } else { f64::NAN }, cm]
        }
        ("nuclei", [first, hop, duration, gap]) if *duration <= 86400. && *first >= 0. => {
            vowels::nuclei(x, y, *first, *hop, *duration, *gap)
        }
        ("stable", [ceiling]) => vowels::stable(rows(x)?, *ceiling),
        ("merge", []) => vowels::merge(rows(x)?),
        ("classify", [a, b]) => vec![vowels::classify(rows(x)?, *a, *b)],
        ("aggregate", []) => vowels::aggregate(rows(x)?),
        ("score", []) => formants::score(rows(x)?, x.len() / 10),
        _ => return Err(InvalidArgument("invalid saved analysis arguments")),
    })
}
