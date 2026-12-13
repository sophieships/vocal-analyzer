//! Harmonic-envelope resonance scale kernel (`benchmarks/resonance_scale/reference.py` & `resonance_scale_curve.py`).
//!
//! Pure scalar `f64`/`f32` + `libm`, zero `unsafe`, so arm64, x86_64 and wasm32 builds
//! compute the exact same bits.

use crate::InvalidArgument;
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

    fn read_bit(&mut self) -> Result<u32, InvalidArgument> {
        let byte = self.data.get(self.byte_idx).ok_or(INVALID_TEMPLATES)?;
        let bit = u32::from((byte >> (7 - self.bit_pos)) & 1);
        self.bit_pos += 1;
        if self.bit_pos == 8 {
            self.bit_pos = 0;
            self.byte_idx += 1;
        }
        Ok(bit)
    }

    fn read_rice(&mut self, k: u8) -> Result<i64, InvalidArgument> {
        let mut q = 0u32;
        while self.read_bit()? == 1 {
            q += 1;
        }
        if k >= 32 || q > (u32::MAX >> k) {
            return Err(INVALID_TEMPLATES);
        }
        let mut zz = q;
        for _ in 0..k {
            zz = (zz << 1) | self.read_bit()?;
        }
        let magnitude = i64::from(zz >> 1);
        Ok(if zz & 1 == 0 {
            magnitude
        } else {
            -magnitude - 1
        })
    }
}

const INVALID_TEMPLATES: InvalidArgument = InvalidArgument("invalid resonance scale templates");

/// Decode the packaged row-major template matrix in dB.
///
/// # Errors
/// Rejects an incompatible header or an incomplete or invalid Rice code.
pub fn decode_packaged_templates() -> Result<Vec<f32>, InvalidArgument> {
    let payload = PACKAGED_TEMPLATES_BIN
        .strip_prefix(b"VRST\x01")
        .ok_or(INVALID_TEMPLATES)?;
    let ([k0, k1, k2, r0, r1, c0, c1], data) =
        payload.split_first_chunk::<7>().ok_or(INVALID_TEMPLATES)?;
    let rows = usize::from(u16::from_le_bytes([*r0, *r1]));
    let cols = usize::from(u16::from_le_bytes([*c0, *c1]));
    if rows != TEMPLATE_COUNT || cols != N_BINS {
        return Err(INVALID_TEMPLATES);
    }

    let mut reader = BitReader::new(data);
    let mut out = Vec::with_capacity(rows * cols);
    for _ in 0..rows {
        let mut level = reader.read_rice(*k0)?;
        out.push((level as f64 / 100.0) as f32);
        let mut delta = reader.read_rice(*k1)?;
        level += delta;
        out.push((level as f64 / 100.0) as f32);
        for _ in 2..cols {
            delta += reader.read_rice(*k2)?;
            level += delta;
            out.push((level as f64 / 100.0) as f32);
        }
    }
    Ok(out)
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
    // rfft would otherwise transform only the first N_FFT samples of a long window.
    if !(1..=N_FFT / 2).contains(&half)
        || center < half
        || center.checked_add(half).is_none_or(|end| end > len)
    {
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
            if let Some(c) = spectrum.get(b as usize) {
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
                let c = spectrum.get(index)?;
                Some(c.re * c.re + c.im * c.im)
            };
            let noise_db = 10.0 * libm::log10(((flank(-0.5)? + flank(0.5)?) * 0.5).max(1e-24));
            // Full weight at 6 dB prominence. A positive floor keeps the tilt fit defined.
            *w.get_mut(j)? = 0.25 + 0.75 * ((db - noise_db) / 6.0).clamp(0.0, 1.0);
        }
        *slot = db;
        if db > max_db {
            max_db = db;
        }
    }

    let mut levels_db = raw_db;
    for level in levels_db.iter_mut().take(count) {
        *level = (*level - max_db).max(FLOOR_DB);
    }

    Some(HarmonicFrame {
        f0_hz,
        first_harmonic: first_k - 1,
        count,
        levels_db,
    })
}

pub type FrameCosts = ([f64; NUM_SHIFTS], [u8; NUM_SHIFTS]);

/// Best-template residual per harmonic (dB^2) and winning template index for one frame across
/// all `NUM_SHIFTS = 49` whole-bin shifts (`-24..=24`).
///
/// Matches `benchmarks/resonance_scale/reference.py::frame_costs` on the same harmonic frame and templates.
///
/// # Errors
/// Rejects missing template rows or harmonic ranges outside the frame.
pub fn single_frame_costs(
    frame: &HarmonicFrame,
    templates: &[f32],
) -> Result<FrameCosts, InvalidArgument> {
    frame_costs(frame, templates, None)
}

/// Gain, tilt and residual energy must use the same weights for a least-squares fit.
pub(crate) fn frame_costs(
    frame: &HarmonicFrame,
    templates: &[f32],
    weights: Option<&[f64; MAX_HARMONICS]>,
) -> Result<FrameCosts, InvalidArgument> {
    let lo = frame.first_harmonic;
    let n = frame.count;
    if !(MIN_HARMONICS..=MAX_HARMONICS).contains(&n)
        || lo > MAX_HARMONICS - n
        || !frame.f0_hz.is_finite()
        || frame.f0_hz <= 0.0
    {
        return Err(InvalidArgument("invalid harmonic frame"));
    }
    let (rows, remainder) = templates.as_chunks::<N_BINS>();
    if rows.len() != TEMPLATE_COUNT || !remainder.is_empty() {
        return Err(INVALID_TEMPLATES);
    }
    let weights = weights.unwrap_or(&[1.0; MAX_HARMONICS]);
    let weight_sum: f64 = weights.iter().take(n).sum();
    let inv_n = 1.0 / weight_sum;
    let gain_val = libm::sqrt(inv_n);

    let mut tilt = [0.0; MAX_HARMONICS];
    let mut log_k_sum = 0.0;
    for (j, (t, w)) in tilt.iter_mut().zip(weights).take(n).enumerate() {
        *t = libm::log((lo + j + 1) as f64);
        log_k_sum += *t * w;
    }
    let log_k_mean = log_k_sum * inv_n;
    let mut tilt_norm_sq = 0.0;
    for (t, w) in tilt.iter_mut().zip(weights).take(n) {
        *t -= log_k_mean;
        tilt_norm_sq += *t * *t * w;
    }
    let tilt_inv_norm = 1.0 / libm::sqrt(tilt_norm_sq);
    let mut lvl_gain = 0.0;
    let mut lvl_tilt = 0.0;
    for ((t, &lv), w) in tilt.iter_mut().zip(&frame.levels_db).zip(weights).take(n) {
        *t *= tilt_inv_norm;
        lvl_gain += lv * gain_val * w;
        lvl_tilt += lv * *t * w;
    }

    let mut level = frame.levels_db;
    let mut level_energy = 0.0;
    for ((lv, t), w) in level.iter_mut().zip(&tilt).zip(weights).take(n) {
        let v = *lv - lvl_gain * gain_val - lvl_tilt * t;
        *lv = v * w;
        level_energy += v * v * w;
    }

    let mut harm_bins = [0.0; MAX_HARMONICS];
    for (j, slot) in harm_bins.iter_mut().take(n).enumerate() {
        *slot = BINS_PER_OCTAVE as f64 * libm::log2((lo + j + 1) as f64);
    }
    let pitch_steps =
        (PITCH_STEPS_PER_BIN as f64 * (libm::log(frame.f0_hz) - u0()) / du()).round_ties_even();
    let inv_steps = 1.0 / PITCH_STEPS_PER_BIN as f64;
    let max_base = (N_BINS - 2) as f64;

    let mut costs = [0.0f64; NUM_SHIFTS];
    let mut best = [0u8; NUM_SHIFTS];

    let mut positions = [(0usize, 0.0); MAX_HARMONICS];
    for (shift_idx, (cost, winner)) in costs.iter_mut().zip(&mut best).enumerate() {
        let shift = shift_idx as i32 - MAX_SHIFT;
        let pitch_shifted = (pitch_steps - (PITCH_STEPS_PER_BIN * shift) as f64) * inv_steps;
        for (slot, bin) in positions.iter_mut().zip(&harm_bins).take(n) {
            let pos = pitch_shifted + bin;
            let floored = libm::floor(pos).clamp(0.0, max_base);
            *slot = (floored as usize, (pos - floored).clamp(0.0, 1.0));
        }

        let mut best_res = f64::INFINITY;
        let mut best_k = 0u8;
        for (k, row) in rows.iter().enumerate() {
            let mut sum_t = 0.0;
            let mut dot_tilt = 0.0;
            let mut sum_t2 = 0.0;
            let mut dot_lt = 0.0;
            let projection = tilt.iter().zip(&level).zip(weights);
            for (&(b, f), ((t, lv), w)) in positions.iter().zip(projection).take(n) {
                let [left, right] = row
                    .get(b..)
                    .and_then(|tail| tail.first_chunk::<2>())
                    .ok_or(INVALID_TEMPLATES)?;
                let t_val = f64::from(*left) * (1.0 - f) + f64::from(*right) * f;
                sum_t += t_val * w;
                dot_tilt += t_val * t * w;
                sum_t2 += t_val * t_val * w;
                dot_lt += lv * t_val;
            }
            let tg = sum_t * gain_val;
            let proj_energy = sum_t2 - tg * tg - dot_tilt * dot_tilt;
            let res = level_energy - 2.0 * dot_lt + proj_energy;
            if res < best_res {
                best_res = res;
                best_k = k as u8;
            }
        }
        *cost = best_res.max(0.0) * inv_n;
        *winner = best_k;
    }

    Ok((costs, best))
}

/// Arg-min of a summed cost curve with parabolic refinement, in whole-bin shifts (`-24..=24`).
pub fn estimate_shift(total: &[f64; NUM_SHIFTS]) -> f64 {
    let i = argmin(total);
    let mut offset = 0.0;
    if let Some(&[y0, y1, y2]) = i
        .checked_sub(1)
        .and_then(|start| total.get(start..)?.first_chunk::<3>())
    {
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
pub fn argmin(values: &[f64; NUM_SHIFTS]) -> usize {
    let [first, ..] = *values;
    minimum(first, values).0
}

fn minimum(first: f64, values: &[f64]) -> (usize, f64) {
    let mut best = (0, first);
    for (i, &value) in values.iter().enumerate().skip(1) {
        if value < best.1 {
            best = (i, value);
        }
    }
    best
}

/// Shape of a resonance-scale cost curve (`benchmarks/resonance_scale/curve.py::CurveShape`).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct CurveShape {
    pub margin: f64,
    pub depth: f64,
    pub competitor: Option<usize>,
}

/// Each plateau contributes its first position if both neighbors are higher.
fn minima(curve: &[f64]) -> impl Iterator<Item = (usize, f64)> + '_ {
    let mut left = None;
    let mut start = 0;
    curve.chunk_by(|a, b| a == b).filter_map(move |run| {
        let pos = start;
        start += run.len();
        let value = *run.first()?;
        let lower_left = left.is_none_or(|v| value < v);
        left = Some(value);
        (lower_left && curve.get(start).is_none_or(|&v| value < v)).then_some((pos, value))
    })
}

/// Depth and closest competing minimum at least eight bins away.
///
/// An empty curve has no minimum.
pub fn curve_shape(curve: &[f64]) -> Option<CurveShape> {
    let first = *curve.first()?;
    let (best, value) = minimum(first, curve);
    let max = curve.iter().copied().fold(first, f64::max);
    let depth = max - value;
    let rival = minima(curve)
        .filter(|(idx, _)| idx.abs_diff(best) >= COMPETITOR_MIN_BINS)
        .reduce(|a, b| if b.1 < a.1 { b } else { a });
    let margin = match rival {
        None => 1.0,
        Some((_, v)) if depth > 0.0 => (v - value) / depth,
        Some(_) => 0.0,
    };
    Some(CurveShape {
        margin,
        depth,
        competitor: rival.map(|(i, _)| i),
    })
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
        let mut weights = [1.0; MAX_HARMONICS];
        weights[3..6].copy_from_slice(&[0.25, 0.5, 0.75]);
        // Each template is affine in log frequency, so every shift leaves only
        // the residual from fitting 1.423481 - 10.475160 * ln(k) to the levels.
        let templates: Vec<_> = (0..N_BINS * TEMPLATE_COUNT)
            .map(|i| (i % N_BINS) as f32 / 32.0)
            .collect();
        let (costs, _) = frame_costs(&frame, &templates, Some(&weights)).unwrap();
        assert!(costs.iter().all(|&v| (v - 6.117636166896287).abs() < 1e-10));
    }

    #[test]
    fn truncated_rice_codes_cannot_supply_missing_bits() {
        assert!(BitReader::new(&[0xff]).read_rice(0).is_err());
        assert!(BitReader::new(&[0]).read_rice(8).is_err());
    }

    #[test]
    fn incomplete_templates_and_harmonic_ranges_are_rejected() {
        let templates = decode_packaged_templates().unwrap();
        let mut frame = extract_harmonic_frame(&[0.0; 800], 16000.0, 400, 160.0).unwrap();
        assert!(single_frame_costs(&frame, &templates[..templates.len() - 1]).is_err());
        frame.first_harmonic = usize::MAX;
        assert!(single_frame_costs(&frame, &templates).is_err());
    }

    #[test]
    fn packaged_templates_decode_with_expected_shape_and_range() {
        let templates = decode_packaged_templates().unwrap();
        assert_eq!(templates.len(), TEMPLATE_COUNT * N_BINS);
        assert!(templates.iter().all(|v| v.is_finite()));
        assert!((f64::from(templates[0]) - 1.74).abs() < 1e-5);
        assert!((f64::from(templates[1]) - 1.72).abs() < 1e-5);
    }

    #[test]
    fn curve_shape_finds_competitor_and_flat_run_minimum() {
        assert!(curve_shape(&[]).is_none());
        let mut curve = [10.0; NUM_SHIFTS];
        curve[31] = 4.0;
        curve[20] = 1.0;
        curve[30] = 4.0;
        let shape = curve_shape(&curve).unwrap();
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
