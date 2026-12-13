//! Harmonic-envelope resonance scale kernel (`benchmarks/resonance_scale/reference.py` & `resonance_scale_curve.py`).
//!
//! Pure scalar `f64`/`f32` + `libm`, zero `unsafe`, so arm64, x86_64 and wasm32 builds
//! compute the exact same bits.

use crate::fft::{Complex, rfft};

pub const SAMPLE_RATE_HZ: u32 = 16_000;
pub const F_LO_HZ: f64 = 150.0;
pub const F_HI_HZ: f64 = 5500.0;
pub const BINS_PER_OCTAVE: usize = 48;
pub const ORIGIN_HZ: f64 = 80.0;
pub const N_BINS: usize = 330;
pub const TEMPLATE_COUNT: usize = 64;
pub const MAX_SHIFT: i32 = 24;
pub const NUM_SHIFTS: usize = (2 * MAX_SHIFT + 1) as usize;
pub const N_FFT: usize = 2048;
pub const FLOOR_DB: f64 = -70.0;
pub const MIN_HARMONICS: usize = 6;
pub const MAX_HARMONICS: usize = 64;
pub const HOP_S: f64 = 0.010;
pub const PITCH_STEPS_PER_BIN: i32 = 4;
pub const COMPETITOR_MIN_BINS: usize = 8;

/// Packaged templates encoded by `scripts/generate_resonance_scale_templates_rust.py`.
const PACKAGED_TEMPLATES_BIN: &[u8] = include_bytes!("resonance_scale_templates_v1.bin");

#[inline]
pub fn u0() -> f64 {
    libm::log(ORIGIN_HZ)
}

#[inline]
pub fn du() -> f64 {
    libm::log(2.0) / BINS_PER_OCTAVE as f64
}

struct BitReader<'a> {
    data: &'a [u8],
    byte_idx: usize,
    bit_pos: u8,
}

impl<'a> BitReader<'a> {
    fn new(data: &'a [u8]) -> Self {
        Self {
            data,
            byte_idx: 0,
            bit_pos: 0,
        }
    }

    fn read_bit(&mut self) -> u32 {
        let byte = self.data.get(self.byte_idx).copied().unwrap_or(0);
        let bit = u32::from((byte >> (7 - self.bit_pos)) & 1);
        self.bit_pos += 1;
        if self.bit_pos == 8 {
            self.bit_pos = 0;
            self.byte_idx += 1;
        }
        bit
    }

    fn read_bits(&mut self, count: u8) -> u32 {
        let mut out = 0u32;
        for _ in 0..count {
            out = (out << 1) | self.read_bit();
        }
        out
    }

    fn read_rice(&mut self, k: u8) -> i32 {
        let mut q = 0u32;
        while self.read_bit() == 1 {
            q += 1;
        }
        let r = self.read_bits(k);
        let zz = (q << k) | r;
        if (zz & 1) == 0 {
            (zz >> 1) as i32
        } else {
            -(((zz >> 1) + 1) as i32)
        }
    }
}

/// Decode the packaged `[TEMPLATE_COUNT, N_BINS]` template matrix (row-major `f32` in dB).
pub fn decode_packaged_templates() -> Vec<f32> {
    assert!(
        PACKAGED_TEMPLATES_BIN.len() >= 12 && &PACKAGED_TEMPLATES_BIN[0..4] == b"VRST",
        "invalid packaged template header"
    );
    let version = PACKAGED_TEMPLATES_BIN[4];
    assert_eq!(version, 1, "unsupported packaged template version");
    let k0 = PACKAGED_TEMPLATES_BIN[5];
    let k1 = PACKAGED_TEMPLATES_BIN[6];
    let k2 = PACKAGED_TEMPLATES_BIN[7];
    let rows = u16::from_le_bytes([PACKAGED_TEMPLATES_BIN[8], PACKAGED_TEMPLATES_BIN[9]]) as usize;
    let cols =
        u16::from_le_bytes([PACKAGED_TEMPLATES_BIN[10], PACKAGED_TEMPLATES_BIN[11]]) as usize;
    assert_eq!(rows, TEMPLATE_COUNT);
    assert_eq!(cols, N_BINS);

    let mut reader = BitReader::new(&PACKAGED_TEMPLATES_BIN[12..]);
    let mut out = Vec::with_capacity(rows * cols);
    for _ in 0..rows {
        let v0 = reader.read_rice(k0);
        let v1 = v0 + reader.read_rice(k1);
        out.push((f64::from(v0) / 100.0) as f32);
        out.push((f64::from(v1) / 100.0) as f32);
        let mut prev2 = v0;
        let mut prev1 = v1;
        for _ in 2..cols {
            let d2 = reader.read_rice(k2);
            let cur = 2 * prev1 - prev2 + d2;
            out.push((f64::from(cur) / 100.0) as f32);
            prev2 = prev1;
            prev1 = cur;
        }
    }
    out
}

/// Extracted harmonic levels for a single voiced 16 kHz frame.
#[derive(Debug, Clone, PartialEq)]
pub struct HarmonicFrame {
    pub f0_hz: f64,
    /// Zero-based index of the first harmonic in the band (`k_first = first_harmonic + 1`).
    pub first_harmonic: usize,
    /// Number of consecutive harmonics in the band (`>= MIN_HARMONICS`).
    pub count: usize,
    /// Relative harmonic levels in dB (`FLOOR_DB..=0.0`), valid for `0..count`.
    pub levels_db: [f64; MAX_HARMONICS],
}

pub(crate) fn harmonic_window(
    len: usize,
    rate: f64,
    center: usize,
    f0_hz: f64,
) -> Option<(usize, usize, usize)> {
    if !f0_hz.is_finite() || f0_hz <= 0.0 || !rate.is_finite() || rate <= 0.0 {
        return None;
    }
    let half_s = (2.0 / f0_hz).clamp(0.0125, 0.025);
    let half = (half_s * rate).round_ties_even() as usize;
    if half == 0 || center < half || center.checked_add(half).is_none_or(|end| end > len) {
        return None;
    }
    let f_max = F_HI_HZ.min(rate * 0.5 - f0_hz);
    let mut first_k: Option<usize> = None;
    let mut count = 0usize;
    for k in 1..=MAX_HARMONICS {
        let fk = k as f64 * f0_hz;
        if fk >= F_LO_HZ && fk <= f_max {
            if first_k.is_none() {
                first_k = Some(k);
            }
            count += 1;
        }
    }
    let first_k = first_k?;
    if count < MIN_HARMONICS {
        return None;
    }

    Some((half, first_k, count))
}

/// Both resonance estimators use the same four-period Hann window and FFT grid.
pub(crate) fn harmonic_spectrum(
    samples: &[f64],
    center: usize,
    half: usize,
) -> Option<Vec<Complex>> {
    let window = samples.get(center.checked_sub(half)?..center.checked_add(half)?)?;
    let denom = window.len().checked_sub(1)? as f64;
    let two_pi = 2.0 * core::f64::consts::PI;
    let mut windowed = Vec::with_capacity(window.len());
    for (i, &sample) in window.iter().enumerate() {
        let w = 0.5 - 0.5 * libm::cos(two_pi * i as f64 / denom);
        windowed.push(sample * w);
    }
    rfft(&windowed, N_FFT).ok()
}

/// Extract one voiced frame's harmonic levels from `samples_16k` centered at `center`.
///
/// Mirrors `benchmarks/resonance_scale/reference.py::harmonic_frames`: a Hann window of four pitch periods
/// clamped to 25–50 ms (`half = round(clamp(2 / f0, 0.0125, 0.025) * rate)`), zero-padded to
/// `N_FFT = 2048`, taking each harmonic's peak within `±0.2 * f0` of `k * f0`.
pub fn extract_harmonic_frame(
    samples_16k: &[f64],
    rate: f64,
    center: usize,
    f0_hz: f64,
) -> Option<HarmonicFrame> {
    extract_with_weights(samples_16k, rate, center, f0_hz, None)
}

/// Optionally measure local prominence from the same spectrum as the harmonic peaks.
pub(crate) fn extract_with_weights(
    samples_16k: &[f64],
    rate: f64,
    center: usize,
    f0_hz: f64,
    mut weights: Option<&mut [f64; MAX_HARMONICS]>,
) -> Option<HarmonicFrame> {
    let (half, first_k, count) = harmonic_window(samples_16k.len(), rate, center, f0_hz)?;
    let spectrum = harmonic_spectrum(samples_16k, center, half)?;
    let n_spec = spectrum.len();
    let step = rate / N_FFT as f64;
    let width = ((0.2 * f0_hz / step).round_ties_even() as isize).max(1);

    let mut raw_db = [0.0f64; MAX_HARMONICS];
    let mut max_db = f64::NEG_INFINITY;
    for (j, slot) in raw_db.iter_mut().enumerate().take(count) {
        let fk = (first_k + j) as f64 * f0_hz;
        let center_bin = (fk / step).round_ties_even() as isize;
        let mut peak_mag = 0.0f64;
        for delta in -width..=width {
            let b = center_bin + delta;
            if b >= 0 && (b as usize) < n_spec {
                let c = spectrum[b as usize];
                let mag = libm::hypot(c.re, c.im);
                if mag > peak_mag {
                    peak_mag = mag;
                }
            }
        }
        let db = 20.0 * libm::log10(peak_mag.max(1e-12));
        if let Some(w) = weights.as_deref_mut() {
            // Compare the peak with mean power halfway to each neighboring harmonic.
            let flank = |offset: f64| {
                let index = ((fk + offset * f0_hz) / step).round_ties_even() as usize;
                let c = spectrum[index];
                c.re * c.re + c.im * c.im
            };
            let noise_db = 10.0 * libm::log10(((flank(-0.5) + flank(0.5)) * 0.5).max(1e-24));
            // Full weight at 6 dB prominence. A positive floor keeps the tilt fit defined.
            w[j] = 0.25 + 0.75 * ((db - noise_db) / 6.0).clamp(0.0, 1.0);
        }
        *slot = db;
        if db > max_db {
            max_db = db;
        }
    }

    let mut levels_db = [0.0f64; MAX_HARMONICS];
    for j in 0..count {
        levels_db[j] = (raw_db[j] - max_db).max(FLOOR_DB);
    }

    Some(HarmonicFrame {
        f0_hz,
        first_harmonic: first_k - 1,
        count,
        levels_db,
    })
}

/// Best-template residual per harmonic (dB^2) and winning template index for one frame across
/// all `NUM_SHIFTS = 49` whole-bin shifts (`-24..=24`).
///
/// Matches `benchmarks/resonance_scale/reference.py::frame_costs` on the same harmonic frame and templates.
pub fn single_frame_costs(
    frame: &HarmonicFrame,
    templates: &[f32],
) -> ([f64; NUM_SHIFTS], [u8; NUM_SHIFTS]) {
    frame_costs(frame, templates, frame.count as f64, |_| 1.0)
}

/// Gain, tilt and residual energy must use the same weights for a least-squares fit.
pub(crate) fn frame_costs(
    frame: &HarmonicFrame,
    templates: &[f32],
    weight_sum: f64,
    weight: impl Fn(usize) -> f64,
) -> ([f64; NUM_SHIFTS], [u8; NUM_SHIFTS]) {
    let lo = frame.first_harmonic;
    let n = frame.count;
    let inv_n = 1.0 / weight_sum;
    let gain_val = libm::sqrt(inv_n);

    let mut log_k = [0.0f64; MAX_HARMONICS];
    let mut log_k_sum = 0.0;
    for (j, slot) in log_k.iter_mut().enumerate().take(n) {
        let lk = libm::log((lo + j + 1) as f64);
        *slot = lk;
        log_k_sum += lk * weight(j);
    }
    let log_k_mean = log_k_sum * inv_n;

    let mut tilt = [0.0f64; MAX_HARMONICS];
    let mut tilt_norm_sq = 0.0;
    for j in 0..n {
        let t = log_k[j] - log_k_mean;
        tilt[j] = t;
        tilt_norm_sq += t * t * weight(j);
    }
    let tilt_inv_norm = 1.0 / libm::sqrt(tilt_norm_sq);
    for t in tilt.iter_mut().take(n) {
        *t *= tilt_inv_norm;
    }

    // Project gain and tilt out of the observed harmonic levels.
    let mut lvl_gain = 0.0;
    let mut lvl_tilt = 0.0;
    for (j, &t) in tilt.iter().enumerate().take(n) {
        let lv = frame.levels_db[j];
        lvl_gain += lv * gain_val * weight(j);
        lvl_tilt += lv * t * weight(j);
    }
    let mut level = [0.0f64; MAX_HARMONICS];
    let mut level_energy = 0.0;
    for j in 0..n {
        let v = frame.levels_db[j] - lvl_gain * gain_val - lvl_tilt * tilt[j];
        level[j] = v * weight(j);
        level_energy += v * v * weight(j);
    }

    // Harmonic bin offsets relative to F0: BINS_PER_OCTAVE * log2(k).
    let mut harm_bins = [0.0f64; MAX_HARMONICS];
    for (j, slot) in harm_bins.iter_mut().enumerate().take(n) {
        *slot = BINS_PER_OCTAVE as f64 * libm::log2((lo + j + 1) as f64);
    }

    let pitch_steps =
        (PITCH_STEPS_PER_BIN as f64 * (libm::log(frame.f0_hz) - u0()) / du()).round_ties_even();
    let inv_steps = 1.0 / PITCH_STEPS_PER_BIN as f64;
    let max_base = (N_BINS - 2) as f64;

    let mut costs = [0.0f64; NUM_SHIFTS];
    let mut best = [0u8; NUM_SHIFTS];

    let mut base_idx = [0usize; MAX_HARMONICS];
    let mut frac = [0.0f64; MAX_HARMONICS];

    for shift_idx in 0..NUM_SHIFTS {
        let shift = shift_idx as i32 - MAX_SHIFT;
        let pitch_shifted = (pitch_steps - (PITCH_STEPS_PER_BIN * shift) as f64) * inv_steps;
        for j in 0..n {
            let pos = pitch_shifted + harm_bins[j];
            let floored = libm::floor(pos).clamp(0.0, max_base);
            base_idx[j] = floored as usize;
            frac[j] = (pos - floored).clamp(0.0, 1.0);
        }

        let mut best_res = f64::INFINITY;
        let mut best_k = 0u8;

        for k in 0..TEMPLATE_COUNT {
            let row = &templates[k * N_BINS..(k + 1) * N_BINS];
            let mut sum_t = 0.0;
            let mut dot_tilt = 0.0;
            let mut sum_t2 = 0.0;
            let mut dot_lt = 0.0;
            for j in 0..n {
                let b = base_idx[j];
                let f = frac[j];
                let t_val = f64::from(row[b]) * (1.0 - f) + f64::from(row[b + 1]) * f;
                sum_t += t_val * weight(j);
                dot_tilt += t_val * tilt[j] * weight(j);
                sum_t2 += t_val * t_val * weight(j);
                dot_lt += level[j] * t_val;
            }
            let tg = sum_t * gain_val;
            let proj_energy = sum_t2 - tg * tg - dot_tilt * dot_tilt;
            let res = level_energy - 2.0 * dot_lt + proj_energy;
            if res < best_res {
                best_res = res;
                best_k = k as u8;
            }
        }
        costs[shift_idx] = best_res.max(0.0) * inv_n;
        best[shift_idx] = best_k;
    }

    (costs, best)
}

/// Arg-min of a summed cost curve with parabolic refinement, in whole-bin shifts (`-24..=24`).
pub fn estimate_shift(total: &[f64; NUM_SHIFTS]) -> f64 {
    let i = argmin(total);
    let mut offset = 0.0;
    if i > 0 && i + 1 < NUM_SHIFTS {
        let y0 = total[i - 1];
        let y1 = total[i];
        let y2 = total[i + 1];
        let denom = y0 - 2.0 * y1 + y2;
        if denom > 0.0 {
            offset = 0.5 * (y0 - y2) / denom;
        }
    }
    (i as i32 - MAX_SHIFT) as f64 + offset
}

/// Convert shift in bins to scale factor `exp(shift_bins * DU)`.
pub fn scale_of(shift_bins: f64) -> f64 {
    libm::exp(shift_bins * du())
}

/// Index of the first minimum value in `values`.
pub fn argmin(values: &[f64]) -> usize {
    let mut best_i = 0usize;
    let mut best_v = values[0];
    for (i, &v) in values.iter().enumerate().skip(1) {
        if v < best_v {
            best_v = v;
            best_i = i;
        }
    }
    best_i
}

/// Shape of a resonance-scale cost curve (`benchmarks/resonance_scale/curve.py::CurveShape`).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct CurveShape {
    pub margin: f64,
    pub depth: f64,
    pub competitor: Option<usize>,
}

/// Indices lower than both neighbors; a flat run counts once at its first index.
pub fn local_minima(curve: &[f64]) -> Vec<usize> {
    if curve.is_empty() {
        return Vec::new();
    }
    let mut starts = Vec::with_capacity(curve.len());
    starts.push(0usize);
    for i in 1..curve.len() {
        if curve[i] != curve[i - 1] {
            starts.push(i);
        }
    }
    let m = starts.len();
    let mut minima = Vec::new();
    for r in 0..m {
        let val = curve[starts[r]];
        let lower_left = r == 0 || val < curve[starts[r - 1]];
        let lower_right = r + 1 == m || val < curve[starts[r + 1]];
        if lower_left && lower_right {
            minima.push(starts[r]);
        }
    }
    minima
}

/// Depth, closest competing minimum (>= `COMPETITOR_MIN_BINS` away), and margin of `curve`.
pub fn curve_shape(curve: &[f64]) -> CurveShape {
    let best = argmin(curve);
    let mut max_v = curve[0];
    for &v in curve.iter().skip(1) {
        if v > max_v {
            max_v = v;
        }
    }
    let depth = max_v - curve[best];
    let mut best_rival: Option<usize> = None;
    for idx in local_minima(curve) {
        if idx.abs_diff(best) >= COMPETITOR_MIN_BINS {
            let replace = match best_rival {
                None => true,
                Some(prev) => curve[idx] < curve[prev],
            };
            if replace {
                best_rival = Some(idx);
            }
        }
    }
    match best_rival {
        None => CurveShape {
            margin: 1.0,
            depth,
            competitor: None,
        },
        Some(rival) => CurveShape {
            margin: if depth > 0.0 {
                (curve[rival] - curve[best]) / depth
            } else {
                0.0
            },
            depth,
            competitor: Some(rival),
        },
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn prominence_preserves_a_clear_peak_beside_an_interharmonic_tone() {
        let samples: Vec<_> = (0..400)
            .map(|i| {
                let phase = core::f64::consts::TAU * i as f64 / 16_000.0;
                libm::sin(200.0 * phase) + 0.25 * libm::sin(300.0 * phase)
            })
            .collect();
        let mut weights = [0.0; MAX_HARMONICS];
        extract_with_weights(&samples, 16_000.0, 200, 200.0, Some(&mut weights)).unwrap();
        assert_eq!(weights[0], 1.0);
        assert_eq!(weights[1], 0.25);
    }

    #[test]
    fn weighted_fit_removes_gain_and_tilt_from_both_spectra() {
        let mut frame = HarmonicFrame {
            f0_hz: 200.0,
            first_harmonic: 0,
            count: 6,
            levels_db: [0.0; MAX_HARMONICS],
        };
        frame.levels_db[..6].copy_from_slice(&[0.0, -4.0, -8.0, -18.0, -20.0, -16.0]);
        let weights = [1.0, 1.0, 1.0, 0.25, 0.5, 0.75];
        // Each template is affine in log frequency, so every shift leaves only
        // the residual from fitting 1.423481 - 10.475160 * ln(k) to the levels.
        let templates: Vec<_> = (0..N_BINS * TEMPLATE_COUNT)
            .map(|i| (i % N_BINS) as f32 / 32.0)
            .collect();
        let (costs, _) = frame_costs(&frame, &templates, 4.5, |j| weights[j]);
        assert!(costs.iter().all(|&v| (v - 6.117636166896287).abs() < 1e-10));
    }

    #[test]
    fn packaged_templates_decode_with_expected_shape_and_range() {
        let templates = decode_packaged_templates();
        assert_eq!(templates.len(), TEMPLATE_COUNT * N_BINS);
        assert!(templates.iter().all(|v| v.is_finite()));
        assert!((f64::from(templates[0]) - 1.74).abs() < 1e-5);
        assert!((f64::from(templates[1]) - 1.72).abs() < 1e-5);
    }

    #[test]
    fn curve_shape_finds_competitor_and_flat_run_minimum() {
        let mut curve = [10.0; NUM_SHIFTS];
        curve[20] = 1.0;
        curve[30] = 4.0;
        let shape = curve_shape(&curve);
        assert_eq!(shape.competitor, Some(30));
        assert!((shape.depth - 9.0).abs() < 1e-12);
        assert!((shape.margin - (3.0 / 9.0)).abs() < 1e-12);
    }

    #[test]
    fn estimate_shift_parabolic_vertex_is_exact() {
        let mut curve = [0.0; NUM_SHIFTS];
        let true_shift = 2.35;
        for (i, slot) in curve.iter_mut().enumerate() {
            let s = (i as i32 - MAX_SHIFT) as f64;
            *slot = (s - true_shift) * (s - true_shift) + 5.0;
        }
        let est = estimate_shift(&curve);
        assert!((est - true_shift).abs() < 1e-12);
    }
}
