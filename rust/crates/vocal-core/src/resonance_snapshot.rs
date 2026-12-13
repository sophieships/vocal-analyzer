//! Real-time personal vowel snapshot calibration and log-frequency shift matching.
//!
//! Calibrates a learner's own sustained-vowel harmonic envelope from a ~1 s comfortable pitch
//! glide, then tracks brightness shift (`shift_pct`) in 50–150 ms without formant peak-picking.
//! Uses peak-snapped harmonic frequencies, `1/f_k` equal-octave density weighting capped at
//! 4.2 kHz, and per-shift baseline support gating (validated on 60 real human SVD speakers ×
//! 3 vowels up to 301 Hz p90 F0). Pure scalar `f64` + `libm`, zero `unsafe`.

use crate::fft::rfft;
use crate::json::{Json, object};
use crate::resonance_scale::{
    FLOOR_DB, MAX_HARMONICS, MAX_SHIFT, N_BINS, N_FFT, NUM_SHIFTS, argmin, curve_shape, du, u0,
};
use crate::rounding::python_round;

pub const SNAPSHOT_F_LO_HZ: f64 = 150.0;
pub const SNAPSHOT_F_HI_EXTRACT_HZ: f64 = 5500.0;
pub const SNAPSHOT_F_HI_MATCH_HZ: f64 = 4200.0;
pub const SNAPSHOT_LOW_BAND_HZ: f64 = 2500.0;
pub const SNAPSHOT_KERNEL_SIGMA_BINS: f64 = 0.65;
pub const SNAPSHOT_MAX_SUPPORT_DIST_BINS: f64 = 1.5;
pub const SNAPSHOT_MIN_HARMONICS: usize = 6;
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
    pub f0_hz: f64,
    pub count: usize,
    pub u_log_hz: [f64; MAX_HARMONICS],
    pub level_db: [f64; MAX_HARMONICS],
}

/// Extract peak-snapped harmonic `(ln(f_peak), relative_db)` observations around `center`.
pub fn extract_peak_snapped_harmonics(
    samples_16k: &[f64],
    rate: f64,
    center: usize,
    f0_hz: f64,
) -> Option<PeakHarmonics> {
    if !f0_hz.is_finite() || f0_hz <= 0.0 || !rate.is_finite() || rate <= 0.0 {
        return None;
    }
    let half_s = (2.0 / f0_hz).clamp(0.0125, 0.025);
    let half = (half_s * rate).round_ties_even() as usize;
    if half == 0 || center < half || center + half > samples_16k.len() {
        return None;
    }

    let win_len = 2 * half;
    let denom = (win_len - 1) as f64;
    let two_pi = 2.0 * core::f64::consts::PI;
    let mut windowed = Vec::with_capacity(win_len);
    let start = center - half;
    for i in 0..win_len {
        let w = 0.5 - 0.5 * libm::cos(two_pi * i as f64 / denom);
        windowed.push(samples_16k[start + i] * w);
    }

    let spectrum = rfft(&windowed, N_FFT).ok()?;
    let n_spec = spectrum.len();
    let step = rate / N_FFT as f64;
    let width = ((0.20 * f0_hz / step).round_ties_even() as isize).max(1);
    let f_max = SNAPSHOT_F_HI_EXTRACT_HZ.min(rate * 0.5 - f0_hz);

    let mut u_log_hz = [0.0f64; MAX_HARMONICS];
    let mut raw_db = [0.0f64; MAX_HARMONICS];
    let mut count = 0usize;
    let mut max_db = f64::NEG_INFINITY;

    for k in 1..=MAX_HARMONICS {
        let f_nom = k as f64 * f0_hz;
        if f_nom < SNAPSHOT_F_LO_HZ || f_nom > f_max {
            continue;
        }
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
        let m0 = libm::hypot(spectrum[pk - 1].re, spectrum[pk - 1].im).max(1e-12);
        let m1 = best_mag.max(1e-12);
        let m2 = libm::hypot(spectrum[pk + 1].re, spectrum[pk + 1].im).max(1e-12);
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
        u_log_hz[count] = libm::log(f_peak);
        raw_db[count] = db;
        if db > max_db {
            max_db = db;
        }
        count += 1;
    }

    if count < SNAPSHOT_MIN_HARMONICS {
        return None;
    }

    let mut level_db = [0.0f64; MAX_HARMONICS];
    for j in 0..count {
        level_db[j] = (raw_db[j] - max_db).max(FLOOR_DB);
    }

    Some(PeakHarmonics {
        f0_hz,
        count,
        u_log_hz,
        level_db,
    })
}

/// Remove unweighted least-squares gain and linear log-frequency tilt from `y` over `u`.
fn project_gain_tilt(u: &[f64], y: &[f64], out: &mut [f64]) {
    let n = u.len();
    let inv_n = 1.0 / n as f64;
    let mut mean_u = 0.0;
    let mut mean_y = 0.0;
    for i in 0..n {
        mean_u += u[i];
        mean_y += y[i];
    }
    mean_u *= inv_n;
    mean_y *= inv_n;

    let mut var_u = 0.0;
    let mut cov = 0.0;
    for i in 0..n {
        let du_i = u[i] - mean_u;
        var_u += du_i * du_i;
        cov += du_i * (y[i] - mean_y);
    }
    let slope = if var_u > 1e-12 { cov / var_u } else { 0.0 };
    for i in 0..n {
        out[i] = (y[i] - mean_y) - slope * (u[i] - mean_u);
    }
}

/// Replace levels with residuals and return their weighted mean square.
fn weighted_residuals(u: &[f64], y: &mut [f64], weights: &[f64], total: f64) -> f64 {
    let inv_w = 1.0 / total;
    let mut mean_u = 0.0;
    let mut mean_y = 0.0;
    for i in 0..u.len() {
        let wn = weights[i] * inv_w;
        mean_u += wn * u[i];
        mean_y += wn * y[i];
    }
    let mut var_u = 0.0;
    let mut cov = 0.0;
    for i in 0..u.len() {
        let wn = weights[i] * inv_w;
        let du_i = u[i] - mean_u;
        var_u += wn * du_i * du_i;
        cov += wn * du_i * (y[i] - mean_y);
    }
    let slope = if var_u > 1e-12 { cov / var_u } else { 0.0 };
    let mut mse = 0.0;
    for i in 0..u.len() {
        let wn = weights[i] * inv_w;
        y[i] = (y[i] - mean_y) - slope * (u[i] - mean_u);
        mse += wn * y[i] * y[i];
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
        let dist = self.dist_bins[base] * (1.0 - frac) + self.dist_bins[base + 1] * frac;
        if dist > SNAPSHOT_MAX_SUPPORT_DIST_BINS {
            return None;
        }
        Some(self.grid_db[base] * (1.0 - frac) + self.grid_db[base + 1] * frac)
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
#[derive(Debug, Default)]
pub struct SnapshotCalibrator {
    obs_u: Vec<f64>,
    obs_res: Vec<f64>,
    f0_min_hz: f64,
    f0_max_hz: f64,
    frame_count: usize,
}

impl SnapshotCalibrator {
    pub fn new() -> Self {
        Self {
            obs_u: Vec::new(),
            obs_res: Vec::new(),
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
        if self.obs_u.len() + obs.count > MAX_CALIBRATION_OBS {
            return;
        }
        let mut res = [0.0f64; MAX_HARMONICS];
        let u = &obs.u_log_hz[..obs.count];
        let y = &obs.level_db[..obs.count];
        if ablation.weighted_tilt {
            // Fit on the matching band. Keep the outer peaks for shifted queries.
            let mut weights = [0.0; MAX_HARMONICS];
            let mut total = 0.0;
            let hi = libm::log(SNAPSHOT_F_HI_MATCH_HZ);
            for (i, &freq) in u.iter().enumerate() {
                if freq <= hi {
                    weights[i] = libm::exp(-freq);
                    total += weights[i];
                }
            }
            if total == 0.0 {
                return;
            }
            res[..obs.count].copy_from_slice(y);
            weighted_residuals(u, &mut res, &weights, total);
        } else {
            project_gain_tilt(u, y, &mut res);
        }
        self.obs_u.extend_from_slice(u);
        self.obs_res.extend_from_slice(&res[..obs.count]);
        if obs.f0_hz < self.f0_min_hz {
            self.f0_min_hz = obs.f0_hz;
        }
        if obs.f0_hz > self.f0_max_hz {
            self.f0_max_hz = obs.f0_hz;
        }
        self.frame_count += 1;
    }

    /// Build the personal envelope from accumulated frames, or return an error reason.
    pub fn finish(&self) -> Result<PersonalSnapshot, &'static str> {
        if self.frame_count < SNAPSHOT_MIN_CALIBRATION_FRAMES || self.obs_u.is_empty() {
            return Err("insufficient_voiced_frames");
        }
        let u0_val = u0();
        let inv_du = 1.0 / du();
        let inv_sigma = 1.0 / SNAPSHOT_KERNEL_SIGMA_BINS;

        let pos_bins: Vec<f64> = self.obs_u.iter().map(|&u| (u - u0_val) * inv_du).collect();

        let mut grid_db = Box::new([0.0f64; N_BINS]);
        let mut dist_bins = Box::new([f64::INFINITY; N_BINS]);

        for bin in 0..N_BINS {
            let b = bin as f64;
            let mut min_d = f64::INFINITY;
            let mut w_sum = 0.0;
            let mut wy_sum = 0.0;
            for (&p, &r) in pos_bins.iter().zip(self.obs_res.iter()) {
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
            dist_bins[bin] = min_d;
            grid_db[bin] = if w_sum > 1e-9 { wy_sum / w_sum } else { 0.0 };
        }

        // Fraction of grid bins in [SNAPSHOT_F_LO_HZ, SNAPSHOT_LOW_BAND_HZ] with support <= 1.5 bins.
        let lo_bin = ((libm::log(SNAPSHOT_F_LO_HZ) - u0_val) * inv_du)
            .ceil()
            .max(0.0) as usize;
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
        .and_then(|_| curve_shape(&costs).competitor)
        .map(|i| libm::sqrt(costs[i]) - libm::sqrt(costs[argmin(&costs)]));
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

    let mut u_in = [0.0f64; MAX_HARMONICS];
    let mut y_in = [0.0f64; MAX_HARMONICS];
    let mut obs_bins = [0.0f64; MAX_HARMONICS];
    let mut w_in = [0.0f64; MAX_HARMONICS];
    let mut is_low = [false; MAX_HARMONICS];
    let mut m = 0usize;

    for j in 0..obs.count {
        let u = obs.u_log_hz[j];
        if u <= u_hi {
            u_in[m] = u;
            y_in[m] = obs.level_db[j];
            obs_bins[m] = (u - u0_val) * inv_du;
            w_in[m] = libm::exp(-u);
            is_low[m] = u <= u_low;
            m += 1;
        }
    }
    if m < SNAPSHOT_MIN_SUPPORTED {
        return SnapshotMatch::withheld("too_few_in_band", m, 0);
    }

    let mut eligible = [true; MAX_HARMONICS];
    if common_support {
        for j in 0..m {
            eligible[j] = (-MAX_SHIFT..=MAX_SHIFT).all(|s| {
                snapshot
                    .supported_level(obs_bins[j] - f64::from(s))
                    .is_some()
            });
        }
    }
    let mut sup_counts = [0usize; NUM_SHIFTS];
    let mut low_counts = [0usize; NUM_SHIFTS];

    let mut sup_u = [0.0f64; MAX_HARMONICS];
    let mut sup_d = [0.0f64; MAX_HARMONICS];
    let mut sup_w = [0.0f64; MAX_HARMONICS];

    for si in 0..NUM_SHIFTS {
        let sb = (si as i32 - MAX_SHIFT) as f64;
        let mut n_sup = 0usize;
        let mut n_low = 0usize;
        let mut w_tot = 0.0;

        for j in 0..m {
            if !eligible[j] {
                continue;
            }
            let Some(t_db) = snapshot.supported_level(obs_bins[j] - sb) else {
                continue;
            };
            sup_u[n_sup] = u_in[j];
            sup_d[n_sup] = y_in[j] - t_db;
            sup_w[n_sup] = w_in[j];
            w_tot += w_in[j];
            if is_low[j] {
                n_low += 1;
            }
            n_sup += 1;
        }

        sup_counts[si] = n_sup;
        low_counts[si] = n_low;
        if n_sup < SNAPSHOT_MIN_SUPPORTED || n_low < SNAPSHOT_MIN_LOW_SUPPORTED || w_tot <= 0.0 {
            continue;
        }

        costs[si] = weighted_residuals(&sup_u[..n_sup], &mut sup_d, &sup_w, w_tot);
    }

    let mut best_i = None;
    let mut best_c = f64::INFINITY;
    let mut max_sup = 0usize;
    let mut max_low = 0usize;
    for si in 0..NUM_SHIFTS {
        if sup_counts[si] > max_sup {
            max_sup = sup_counts[si];
        }
        if low_counts[si] > max_low {
            max_low = low_counts[si];
        }
        if costs[si].is_finite() && costs[si] < best_c {
            best_c = costs[si];
            best_i = Some(si);
        }
    }

    let Some(bi) = best_i else {
        return SnapshotMatch::withheld("insufficient_baseline_support", max_sup, max_low);
    };
    if bi == 0 || bi == NUM_SHIFTS - 1 {
        return SnapshotMatch::withheld("shift_out_of_range", sup_counts[bi], low_counts[bi]);
    }

    let mut offset = 0.0;
    if costs[bi - 1].is_finite() && costs[bi + 1].is_finite() {
        let y0 = costs[bi - 1];
        let y1 = costs[bi];
        let y2 = costs[bi + 1];
        let denom = y0 - 2.0 * y1 + y2;
        if denom > 1e-12 {
            offset = (0.5 * (y0 - y2) / denom).clamp(-0.5, 0.5);
        }
    }
    let shift_bins = (bi as i32 - MAX_SHIFT) as f64 + offset;
    let shift_pct = python_round(100.0 * (libm::exp(shift_bins * du_val) - 1.0), 2);
    let fit_rms_db = python_round(libm::sqrt(best_c.max(0.0)), 2);
    let n_sup = sup_counts[bi];
    let n_low = low_counts[bi];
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
