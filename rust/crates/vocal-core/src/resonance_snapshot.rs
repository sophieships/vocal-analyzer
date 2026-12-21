//! Real-time personal vowel snapshot calibration and log-frequency shift matching.
//!
//! Calibrates a learner's own sustained-vowel harmonic envelope from a ~1 s comfortable pitch
//! glide, then tracks brightness shift (`shift_pct`) in 50–150 ms without formant peak-picking.
//! Uses peak-snapped harmonic frequencies, `1/f_k` equal-octave density weighting capped at
//! 4.2 kHz, and per-shift baseline support gating (validated on 60 real human SVD speakers ×
//! 3 vowels up to 301 Hz p90 F0). Pure scalar `f64` + `libm`, zero `unsafe`.

use crate::json::{Json, object};
use crate::resonance_scale::{
    F_LO_HZ, FLOOR_DB, MAX_HARMONICS, MAX_SHIFT, MIN_HARMONICS, N_BINS, N_FFT, NUM_SHIFTS, argmin,
    curve_shape, du, harmonic_spectrum, harmonic_window, u0,
};
use crate::rounding::python_round;

pub const SNAPSHOT_F_HI_MATCH_HZ: f64 = 4200.0;
pub const SNAPSHOT_LOW_BAND_HZ: f64 = 2500.0;
pub const SNAPSHOT_KERNEL_SIGMA_BINS: f64 = 0.65;
pub const SNAPSHOT_MAX_SUPPORT_DIST_BINS: f64 = 1.5;
pub const SNAPSHOT_MIN_SUPPORTED: usize = 5;
pub const SNAPSHOT_MIN_LOW_SUPPORTED: usize = 2;
pub const SNAPSHOT_MIN_CALIBRATION_FRAMES: usize = 5;
pub const SNAPSHOT_HOP_S: f64 = 0.020;

const MAX_CALIBRATION_OBS: usize = 12_000;

/// Rust replay controls. The live bindings retain per-shift support and unweighted calibration.
#[derive(Debug, Default, Clone, Copy, PartialEq, Eq)]
pub struct SnapshotAblation {
    pub common_support: bool,
    pub weighted_tilt: bool,
}

/// Peak-snapped harmonic frequencies and relative levels for one voiced frame.
#[derive(Debug, Clone, PartialEq)]
pub struct PeakHarmonics {
    f0_hz: f64,
    count: usize,
    peaks: [(f64, f64); MAX_HARMONICS],
}

impl PeakHarmonics {
    /// Build a frame from finite (log frequency, relative dB) pairs.
    /// Reject invalid pitch or a frame outside the supported harmonic count.
    pub fn from_peaks(f0_hz: f64, peaks: &[(f64, f64)]) -> Option<Self> {
        if !f0_hz.is_finite()
            || f0_hz <= 0.0
            || !(MIN_HARMONICS..=MAX_HARMONICS).contains(&peaks.len())
            || peaks
                .iter()
                .any(|(u, level)| !u.is_finite() || !level.is_finite())
        {
            return None;
        }
        let mut frame = Self {
            f0_hz,
            count: peaks.len(),
            peaks: [(0.0, 0.0); MAX_HARMONICS],
        };
        frame.peaks.get_mut(..frame.count)?.copy_from_slice(peaks);
        Some(frame)
    }

    fn iter(&self) -> impl Iterator<Item = (f64, f64)> + '_ {
        self.peaks.iter().take(self.count).copied()
    }
}

/// Extract peak-snapped harmonic `(ln(f_peak), relative_db)` observations around `center`.
pub fn extract_peak_snapped_harmonics(
    samples_16k: &[f64],
    rate: f64,
    center: usize,
    f0_hz: f64,
) -> Option<PeakHarmonics> {
    let (half, first_k, harmonics) = harmonic_window(samples_16k.len(), rate, center, f0_hz)?;
    let spectrum = harmonic_spectrum(samples_16k, center, half)?;
    let n_spec = spectrum.len();
    let step = rate / N_FFT as f64;
    let width = ((0.20 * f0_hz / step).round_ties_even() as isize).max(1);
    let mut peaks = [(0.0, 0.0); MAX_HARMONICS];
    let mut count = 0;
    let mut max_db = f64::NEG_INFINITY;

    for k in first_k..first_k + harmonics {
        let f_nom = k as f64 * f0_hz;
        let c_bin = (f_nom / step).round_ties_even() as isize;
        let lo = (c_bin - width).max(1) as usize;
        let hi = (c_bin + width).min((n_spec as isize) - 2);
        if hi <= lo as isize {
            continue;
        }
        let hi = hi as usize;
        let mut pk = lo;
        let mut best_mag = -1.0f64;
        for (b, c) in spectrum.iter().enumerate().take(hi + 1).skip(lo) {
            let mag = libm::hypot(c.re, c.im);
            if mag > best_mag {
                best_mag = mag;
                pk = b;
            }
        }
        let [left, _, right] = spectrum.get(pk - 1..)?.first_chunk::<3>()?;
        let m0 = libm::hypot(left.re, left.im).max(1e-12);
        let m1 = best_mag.max(1e-12);
        let m2 = libm::hypot(right.re, right.im).max(1e-12);
        let y0 = libm::log(m0);
        let y1 = libm::log(m1);
        let y2 = libm::log(m2);
        let d = y0 - 2.0 * y1 + y2;
        let delta = if d < -1e-12 {
            (0.5 * (y0 - y2) / d).clamp(-0.5, 0.5)
        } else {
            0.0
        };
        let f_peak = (pk as f64 + delta) * step;
        if f_peak <= 0.0 {
            continue;
        }
        let db = 20.0 * libm::log10(m1);
        *peaks.get_mut(count)? = (libm::log(f_peak), db);
        if db > max_db {
            max_db = db;
        }
        count += 1;
    }

    let peaks = peaks.get_mut(..count)?;
    for (_, level) in peaks.iter_mut() {
        *level = (*level - max_db).max(FLOOR_DB);
    }
    PeakHarmonics::from_peaks(f0_hz, peaks)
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

#[derive(Clone, Copy, Default)]
struct WeightedPeak {
    u: f64,
    level: f64,
    weight: f64,
}

/// Replace levels with residuals and return their weighted mean square.
fn weighted_residuals(peaks: &mut [WeightedPeak; MAX_HARMONICS], count: usize, total: f64) -> f64 {
    let inv_w = 1.0 / total;
    let mut mean_u = 0.0;
    let mut mean_y = 0.0;
    for p in peaks.iter().take(count) {
        let wn = p.weight * inv_w;
        mean_u += wn * p.u;
        mean_y += wn * p.level;
    }
    let mut var_u = 0.0;
    let mut cov = 0.0;
    for p in peaks.iter().take(count) {
        let wn = p.weight * inv_w;
        let du_i = p.u - mean_u;
        var_u += wn * du_i * du_i;
        cov += wn * du_i * (p.level - mean_y);
    }
    let slope = if var_u > 1e-12 { cov / var_u } else { 0.0 };
    let mut mse = 0.0;
    for p in peaks.iter_mut().take(count) {
        let wn = p.weight * inv_w;
        p.level = (p.level - mean_y) - slope * (p.u - mean_u);
        mse += wn * p.level * p.level;
    }
    mse
}

/// Calibrated personal vowel envelope on the 48-bin/octave log-frequency grid.
#[derive(Debug, Clone, PartialEq)]
pub struct PersonalSnapshot {
    pub grid_db: Box<[f64; N_BINS]>,
    pub dist_bins: Box<[f64; N_BINS]>,
    pub f0_min_hz: f64,
    pub f0_max_hz: f64,
    pub frame_count: usize,
    pub coverage_below_2500_hz: f64,
}

impl PersonalSnapshot {
    fn supported_level(&self, q: f64) -> Option<f64> {
        if !(0.0..=(N_BINS - 2) as f64).contains(&q) {
            return None;
        }
        let base = libm::floor(q) as usize;
        let frac = q - base as f64;
        let [d0, d1] = self.dist_bins.get(base..)?.first_chunk::<2>()?;
        let dist = d0 * (1.0 - frac) + d1 * frac;
        if dist > SNAPSHOT_MAX_SUPPORT_DIST_BINS {
            return None;
        }
        let [y0, y1] = self.grid_db.get(base..)?.first_chunk::<2>()?;
        Some(y0 * (1.0 - frac) + y1 * frac)
    }

    pub fn glide_semitones(&self) -> f64 {
        if self.f0_min_hz > 0.0 && self.f0_max_hz >= self.f0_min_hz {
            12.0 * libm::log2(self.f0_max_hz / self.f0_min_hz)
        } else {
            0.0
        }
    }

    pub fn summary_wire(&self) -> Json {
        object([
            ("frame_count", Json::Int(self.frame_count as i64)),
            ("f0_min_hz", Json::Float(python_round(self.f0_min_hz, 1))),
            ("f0_max_hz", Json::Float(python_round(self.f0_max_hz, 1))),
            (
                "glide_semitones",
                Json::Float(python_round(self.glide_semitones(), 2)),
            ),
            (
                "coverage_below_2500_hz",
                Json::Float(python_round(self.coverage_below_2500_hz, 3)),
            ),
        ])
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
    pub fn finish(&self) -> Result<PersonalSnapshot, &'static str> {
        if self.frame_count < SNAPSHOT_MIN_CALIBRATION_FRAMES || self.observations.is_empty() {
            return Err("insufficient_voiced_frames");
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

/// Output of matching one live voiced frame against a [`PersonalSnapshot`].
#[derive(Debug, Clone, PartialEq)]
pub struct SnapshotMatch {
    pub shift_pct: Option<f64>,
    pub fit_rms_db: Option<f64>,
    pub supported_harmonics: usize,
    pub supported_low_harmonics: usize,
    pub confidence: &'static str,
    pub reason: Option<&'static str>,
}

impl SnapshotMatch {
    pub fn withheld(reason: &'static str, supported: usize, low: usize) -> Self {
        Self {
            shift_pct: None,
            fit_rms_db: None,
            supported_harmonics: supported,
            supported_low_harmonics: low,
            confidence: "unavailable",
            reason: Some(reason),
        }
    }

    pub fn to_wire(&self) -> Json {
        let opt_f =
            |v: Option<f64>| v.map_or(Json::Null, |x| Json::Float(if x == 0.0 { 0.0 } else { x }));
        object([
            ("shift_pct", opt_f(self.shift_pct)),
            ("fit_rms_db", opt_f(self.fit_rms_db)),
            (
                "supported_harmonics",
                Json::Int(self.supported_harmonics as i64),
            ),
            (
                "supported_low_harmonics",
                Json::Int(self.supported_low_harmonics as i64),
            ),
            ("confidence", Json::Str(self.confidence.to_owned())),
            (
                "reason",
                self.reason.map_or(Json::Null, |r| Json::Str(r.to_owned())),
            ),
        ])
    }
}

/// Match one frame's peak-snapped harmonics against `snapshot` using `1/f_k` weighting <= 4.2 kHz.
pub fn match_harmonics(obs: &PeakHarmonics, snapshot: &PersonalSnapshot) -> SnapshotMatch {
    match_on_grid(obs, snapshot, false, &mut [f64::INFINITY; NUM_SHIFTS])
}

/// Also report the RMS gap in dB to the best distinct local minimum on the shift grid.
pub fn match_harmonics_with(
    obs: &PeakHarmonics,
    snapshot: &PersonalSnapshot,
    ablation: SnapshotAblation,
) -> (SnapshotMatch, Option<f64>) {
    let mut costs = [f64::INFINITY; NUM_SHIFTS];
    let result = match_on_grid(obs, snapshot, ablation.common_support, &mut costs);
    let gap = result
        .shift_pct
        .and_then(|_| curve_shape(&costs)?.competitor)
        .and_then(|i| Some(libm::sqrt(*costs.get(i)?) - libm::sqrt(*costs.get(argmin(&costs))?)));
    (result, gap)
}

fn match_on_grid(
    obs: &PeakHarmonics,
    snapshot: &PersonalSnapshot,
    common_support: bool,
    costs: &mut [f64; NUM_SHIFTS],
) -> SnapshotMatch {
    let u_hi = libm::log(SNAPSHOT_F_HI_MATCH_HZ);
    let u_low = libm::log(SNAPSHOT_LOW_BAND_HZ);
    let u0_val = u0();
    let du_val = du();
    let inv_du = 1.0 / du_val;

    let mut candidates = [(0.0, WeightedPeak::default()); MAX_HARMONICS];
    let mut in_band = 0;
    let mut eligible = 0;
    let peaks = obs
        .iter()
        .filter(|(u, _)| *u <= u_hi)
        .filter_map(|(u, level)| {
            in_band += 1;
            let bin = (u - u0_val) * inv_du;
            if common_support
                && !(-MAX_SHIFT..=MAX_SHIFT)
                    .all(|s| snapshot.supported_level(bin - f64::from(s)).is_some())
            {
                return None;
            }
            Some((
                bin,
                WeightedPeak {
                    u,
                    level,
                    weight: libm::exp(-u),
                },
            ))
        });
    for (slot, peak) in candidates.iter_mut().zip(peaks) {
        *slot = peak;
        eligible += 1;
    }
    if in_band < SNAPSHOT_MIN_SUPPORTED {
        return SnapshotMatch::withheld("too_few_in_band", in_band, 0);
    }

    let mut supported = [WeightedPeak::default(); MAX_HARMONICS];
    let mut best = None;
    let mut best_c = f64::INFINITY;
    let mut max_sup = 0usize;
    let mut max_low = 0usize;
    for (si, cost) in costs.iter_mut().enumerate() {
        let sb = (si as i32 - MAX_SHIFT) as f64;
        let mut n_sup = 0;
        let mut n_low = 0;
        let mut w_tot = 0.0;
        let matches = candidates.iter().take(eligible).filter_map(|&(bin, peak)| {
            let baseline = snapshot.supported_level(bin - sb)?;
            Some(WeightedPeak {
                level: peak.level - baseline,
                ..peak
            })
        });
        // Each candidate comes from one of at most MAX_HARMONICS observed peaks.
        for (slot, peak) in supported.iter_mut().zip(matches) {
            *slot = peak;
            w_tot += peak.weight;
            n_low += usize::from(peak.u <= u_low);
            n_sup += 1;
        }
        max_sup = max_sup.max(n_sup);
        max_low = max_low.max(n_low);
        if n_sup < SNAPSHOT_MIN_SUPPORTED || n_low < SNAPSHOT_MIN_LOW_SUPPORTED || w_tot <= 0.0 {
            continue;
        }

        *cost = weighted_residuals(&mut supported, n_sup, w_tot);
        if cost.is_finite() && *cost < best_c {
            best_c = *cost;
            best = Some((si, n_sup, n_low));
        }
    }

    let Some((bi, n_sup, n_low)) = best else {
        return SnapshotMatch::withheld("insufficient_baseline_support", max_sup, max_low);
    };
    let Some([y0, y1, y2]) = bi
        .checked_sub(1)
        .and_then(|start| costs.get(start..)?.first_chunk::<3>())
        .copied()
    else {
        return SnapshotMatch::withheld("shift_out_of_range", n_sup, n_low);
    };

    let mut offset = 0.0;
    if y0.is_finite() && y2.is_finite() {
        let denom = y0 - 2.0 * y1 + y2;
        if denom > 1e-12 {
            offset = (0.5 * (y0 - y2) / denom).clamp(-0.5, 0.5);
        }
    }
    let shift_bins = (bi as i32 - MAX_SHIFT) as f64 + offset;
    let shift_pct = python_round(100.0 * (libm::exp(shift_bins * du_val) - 1.0), 2);
    let fit_rms_db = python_round(libm::sqrt(best_c.max(0.0)), 2);
    let confidence = if n_sup >= 8 && n_low >= 3 && fit_rms_db <= 6.0 {
        "high"
    } else if n_sup >= 6 {
        "moderate"
    } else {
        "low"
    };

    SnapshotMatch {
        shift_pct: Some(shift_pct),
        fit_rms_db: Some(fit_rms_db),
        supported_harmonics: n_sup,
        supported_low_harmonics: n_low,
        confidence,
        reason: None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn interpolation_needs_a_supported_pair_even_at_the_grid_edge() {
        let mut snapshot = PersonalSnapshot {
            grid_db: Box::new([0.0; N_BINS]),
            dist_bins: Box::new([0.0; N_BINS]),
            f0_min_hz: 160.0,
            f0_max_hz: 160.0,
            frame_count: 5,
            coverage_below_2500_hz: 1.0,
        };
        let last = N_BINS - 2;
        snapshot.grid_db[last] = 8.0;
        assert_eq!(snapshot.supported_level(last as f64 - 0.5), Some(4.0));
        assert_eq!(snapshot.supported_level(last as f64), Some(8.0));
        assert_eq!(snapshot.supported_level(last as f64 + 0.5), None);
        snapshot.dist_bins[last] = 4.0;
        assert_eq!(snapshot.supported_level(last as f64 - 0.5), None);
    }
}
