//! Fast realtime level, clipping and silence helpers.
//!
//! Samples arrive as float32. The mean square is summed in float64, and the clipping
//! comparison runs in float32: the committed reference packets come from NumPy 2, which
//! compares a float32 array with a Python float in float32, and the clip counts must
//! match theirs.

use crate::InvalidArgument;
use crate::numeric::mean;

pub const DBFS_FLOOR_DB: f64 = -120.0;
pub const DEFAULT_SILENCE_RMS: f64 = 1e-4;
pub const DEFAULT_CLIPPING_THRESHOLD: f64 = 0.999;

/// Immediate input level metrics for one frame or packet.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct LevelMetrics {
    pub sample_count: usize,
    pub rms: f64,
    pub peak: f64,
    pub rms_dbfs: Option<f64>,
    pub peak_dbfs: Option<f64>,
    pub clipping_fraction: f64,
    pub is_silence: bool,
}

/// Convert a 0..1 full-scale amplitude to dBFS, or `None` for silence.
pub fn amplitude_to_dbfs(value: f64, floor_db: f64) -> Option<f64> {
    if value <= 0.0 {
        return None;
    }
    let db = 20.0 * libm::log10(value);
    // Python's max(floor_db, db) keeps its first argument unless the second is larger.
    Some(if db > floor_db { db } else { floor_db })
}

/// The reference's checks on the two thresholds, which run before any sample is read.
///
/// # Errors
/// Rejects a negative silence threshold or a clipping threshold outside `(0, 1]`.
pub fn validate_level_thresholds(
    silence_rms: f64,
    clipping_threshold: f64,
) -> Result<(), InvalidArgument> {
    if silence_rms < 0.0 {
        return Err(InvalidArgument("silence_rms must be non-negative"));
    }
    if !(0.0 < clipping_threshold && clipping_threshold <= 1.0) {
        return Err(InvalidArgument("clipping_threshold must be in (0, 1]"));
    }
    Ok(())
}

/// Return realtime-safe level and clipping metrics for mono float32 samples.
///
/// # Errors
/// Fails if [`validate_level_thresholds`] rejects the settings or any sample is non-finite.
pub fn compute_level_metrics(
    samples: &[f32],
    silence_rms: f64,
    clipping_threshold: f64,
) -> Result<LevelMetrics, InvalidArgument> {
    validate_level_thresholds(silence_rms, clipping_threshold)?;
    if !samples.iter().all(|sample| sample.is_finite()) {
        return Err(InvalidArgument("samples must be finite"));
    }
    let Some(first) = samples.first() else {
        return Ok(LevelMetrics {
            sample_count: 0,
            rms: 0.0,
            peak: 0.0,
            rms_dbfs: None,
            peak_dbfs: None,
            clipping_fraction: 0.0,
            is_silence: true,
        });
    };

    // float32 squares are exact in float64, and np.mean sums them pairwise.
    let squares: Vec<f64> = samples
        .iter()
        .map(|&sample| f64::from(sample) * f64::from(sample))
        .collect();
    let rms = mean(&squares).sqrt();
    let peak = f64::from(samples.iter().fold(first.abs(), |peak, sample| {
        if sample.abs() > peak {
            sample.abs()
        } else {
            peak
        }
    }));
    let threshold = clipping_threshold as f32;
    let clipped = samples
        .iter()
        .filter(|sample| sample.abs() >= threshold)
        .count();
    let clipping_fraction = clipped as f64 / samples.len() as f64;
    let is_silence = rms <= silence_rms;
    Ok(LevelMetrics {
        sample_count: samples.len(),
        rms,
        peak,
        rms_dbfs: if is_silence {
            None
        } else {
            amplitude_to_dbfs(rms, DBFS_FLOOR_DB)
        },
        peak_dbfs: if peak <= 0.0 {
            None
        } else {
            amplitude_to_dbfs(peak, DBFS_FLOOR_DB)
        },
        clipping_fraction,
        is_silence,
    })
}
