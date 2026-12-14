//! Collect voiced glide frames and fit the personal vowel envelope.

use super::{
    PeakHarmonics, PersonalSnapshot, SNAPSHOT_F_HI_MATCH_HZ, SNAPSHOT_LOW_BAND_HZ,
    SNAPSHOT_MAX_SUPPORT_DIST_BINS, SnapshotAblation, WeightedPeak, weighted_residuals,
};
use crate::resonance_scale::{F_LO_HZ, MAX_HARMONICS, N_BINS, du, u0};

pub const SNAPSHOT_KERNEL_SIGMA_BINS: f64 = 0.65;
pub const SNAPSHOT_MIN_CALIBRATION_FRAMES: usize = 5;
const MAX_CALIBRATION_OBS: usize = 12_000;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CalibrationError {
    NotCalibrating,
    InsufficientVoicedFrames,
}

impl CalibrationError {
    pub fn code(self) -> &'static str {
        match self {
            Self::NotCalibrating => "not_calibrating",
            Self::InsufficientVoicedFrames => "insufficient_voiced_frames",
        }
    }
}

/// Accumulates voiced frames from a ~1 s vowel glide to build a [`PersonalSnapshot`].
#[derive(Debug)]
pub struct SnapshotCalibrator {
    observations: Vec<(f64, f64)>,
    f0_min_hz: f64,
    f0_max_hz: f64,
    frame_count: usize,
}

impl Default for SnapshotCalibrator {
    fn default() -> Self {
        Self::new()
    }
}

impl SnapshotCalibrator {
    pub fn new() -> Self {
        Self {
            observations: Vec::new(),
            f0_min_hz: f64::INFINITY,
            f0_max_hz: 0.0,
            frame_count: 0,
        }
    }

    pub fn frame_count(&self) -> usize {
        self.frame_count
    }

    pub fn add_harmonics(&mut self, obs: &PeakHarmonics) {
        self.add_harmonics_with(obs, SnapshotAblation::default());
    }

    pub fn add_harmonics_with(&mut self, obs: &PeakHarmonics, ablation: SnapshotAblation) {
        if self.observations.len() + obs.count > MAX_CALIBRATION_OBS {
            return;
        }
        if ablation.weighted_tilt {
            // Fit on the matching band. Keep the outer peaks for shifted queries.
            let mut peaks = [WeightedPeak::default(); MAX_HARMONICS];
            let mut total = 0.0;
            let hi = libm::log(SNAPSHOT_F_HI_MATCH_HZ);
            for (peak, (u, level)) in peaks.iter_mut().zip(obs.iter()) {
                let weight = if u <= hi { libm::exp(-u) } else { 0.0 };
                *peak = WeightedPeak { u, level, weight };
                total += weight;
            }
            if total == 0.0 {
                return;
            }
            weighted_residuals(&mut peaks, obs.count, total);
            self.observations
                .extend(peaks.iter().take(obs.count).map(|p| (p.u, p.level)));
        } else {
            let mut res = [0.0; MAX_HARMONICS];
            project_gain_tilt(obs, &mut res);
            self.observations
                .extend(obs.iter().zip(res).map(|((u, _), r)| (u, r)));
        }
        if obs.f0_hz < self.f0_min_hz {
            self.f0_min_hz = obs.f0_hz;
        }
        if obs.f0_hz > self.f0_max_hz {
            self.f0_max_hz = obs.f0_hz;
        }
        self.frame_count += 1;
    }

    /// Build the personal envelope from accumulated frames.
    ///
    /// # Errors
    /// Returns `insufficient_voiced_frames` if fewer than five frames contributed peaks.
    pub fn finish(&self) -> Result<PersonalSnapshot, CalibrationError> {
        if self.frame_count < SNAPSHOT_MIN_CALIBRATION_FRAMES || self.observations.is_empty() {
            return Err(CalibrationError::InsufficientVoicedFrames);
        }
        let u0_val = u0();
        let inv_du = 1.0 / du();
        let inv_sigma = 1.0 / SNAPSHOT_KERNEL_SIGMA_BINS;

        let pos_bins: Vec<_> = self
            .observations
            .iter()
            .map(|&(u, r)| ((u - u0_val) * inv_du, r))
            .collect();

        let mut grid_db = Box::new([0.0f64; N_BINS]);
        let mut dist_bins = Box::new([f64::INFINITY; N_BINS]);

        for (bin, (dist, level)) in dist_bins.iter_mut().zip(grid_db.iter_mut()).enumerate() {
            let b = bin as f64;
            let mut min_d = f64::INFINITY;
            let mut w_sum = 0.0;
            let mut wy_sum = 0.0;
            for &(p, r) in &pos_bins {
                let d = (b - p).abs();
                if d < min_d {
                    min_d = d;
                }
                if d <= 5.0 * SNAPSHOT_KERNEL_SIGMA_BINS {
                    let z = d * inv_sigma;
                    let w = libm::exp(-0.5 * z * z);
                    w_sum += w;
                    wy_sum += w * r;
                }
            }
            *dist = min_d;
            *level = if w_sum > 1e-9 { wy_sum / w_sum } else { 0.0 };
        }

        // Fraction of grid bins in [F_LO_HZ, SNAPSHOT_LOW_BAND_HZ] with support <= 1.5 bins.
        let lo_bin = ((libm::log(F_LO_HZ) - u0_val) * inv_du).ceil().max(0.0) as usize;
        let hi_bin = (((libm::log(SNAPSHOT_LOW_BAND_HZ) - u0_val) * inv_du).floor() as usize)
            .min(N_BINS - 1);
        let mut supported_bins = 0usize;
        let total_bins = hi_bin.saturating_sub(lo_bin) + 1;
        for &d in dist_bins.iter().take(hi_bin + 1).skip(lo_bin) {
            if d <= SNAPSHOT_MAX_SUPPORT_DIST_BINS {
                supported_bins += 1;
            }
        }
        let coverage = supported_bins as f64 / total_bins.max(1) as f64;

        Ok(PersonalSnapshot {
            grid_db,
            dist_bins,
            f0_min_hz: self.f0_min_hz,
            f0_max_hz: self.f0_max_hz,
            frame_count: self.frame_count,
            coverage_below_2500_hz: coverage,
        })
    }
}

/// Remove unweighted least-squares gain and linear log-frequency tilt.
fn project_gain_tilt(obs: &PeakHarmonics, out: &mut [f64; MAX_HARMONICS]) {
    let inv_n = 1.0 / obs.count as f64;
    let mut mean_u = 0.0;
    let mut mean_y = 0.0;
    for (u, y) in obs.iter() {
        mean_u += u;
        mean_y += y;
    }
    mean_u *= inv_n;
    mean_y *= inv_n;

    let mut var_u = 0.0;
    let mut cov = 0.0;
    for (u, y) in obs.iter() {
        let du_i = u - mean_u;
        var_u += du_i * du_i;
        cov += du_i * (y - mean_y);
    }
    let slope = if var_u > 1e-12 { cov / var_u } else { 0.0 };
    for (residual, (u, y)) in out.iter_mut().zip(obs.iter()) {
        *residual = (y - mean_y) - slope * (u - mean_u);
    }
}
