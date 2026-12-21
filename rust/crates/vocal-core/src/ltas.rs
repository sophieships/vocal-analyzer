//! Long-term spectrum in 100 Hz bands, averaged in linear power.

use crate::fft::rfft;
use crate::memo::{Caches, with_caches};
use crate::numeric::{mean, polyfit_linear, sum};
use crate::rounding::python_round;
use core::f64::consts::PI;

#[derive(Debug, Default)]
pub struct Ltas {
    pub alpha_ratio_db: Option<f64>,
    pub hammarberg_index_db: Option<f64>,
    pub spectral_slope_db_per_oct: Option<f64>,
    /// Mean square per complete 100 Hz band, starting at DC.
    pub band_power: Vec<f64>,
}

// Welch averaging with 50% overlap. Sine and cosine tapers sum to one
// in power. Leave the outer edges untapered, including a single window.
fn spectrum(samples: &[f64], n: usize) -> Option<Vec<f64>> {
    let hop = n / 2;
    let mut power = vec![0.0; hop + 1];
    let overlap = if samples.len() > n { hop } else { 0 };
    let taper: Vec<_> = (0..overlap)
        .map(|i| libm::sin(PI * (i as f64 + 0.5) / n as f64))
        .collect();
    for start in (0..samples.len()).step_by(hop) {
        let end = (start + n).min(samples.len());
        let mut block = samples.get(start..end)?.to_vec();
        if start > 0 {
            for (v, w) in block.get_mut(..hop)?.iter_mut().zip(&taper) {
                *v *= w;
            }
        }
        if end < samples.len() {
            for (v, w) in block.get_mut(hop..)?.iter_mut().zip(taper.iter().rev()) {
                *v *= w;
            }
        }
        for (p, z) in power.iter_mut().zip(rfft(&block, n).ok()?) {
            *p += z.re * z.re + z.im * z.im;
        }
        if end == samples.len() {
            break;
        }
    }
    Some(power)
}

fn maximum(db: &[f64], bands: core::ops::Range<usize>) -> Option<f64> {
    let region = db.get(bands.clone())?;
    let mut peak = region.first()?.max(*region.last()?);
    // Only the center must lie in the target band. Its neighbors can be outside.
    for (i, &[left, mid, right]) in db.array_windows::<3>().enumerate() {
        if bands.contains(&(i + 1)) && mid > left && mid >= right {
            let diff = right - left;
            peak = peak.max(mid + diff * diff / (8.0 * (2.0 * mid - left - right)));
        }
    }
    Some(peak)
}

/// Returns no spectrum for non-finite samples, insufficient frequency
/// resolution, a rate below 200 Hz or a failed transform.
pub fn ltas(samples: &[f64], rate: u32) -> Option<Ltas> {
    let n = samples.len().min(1 << 18).next_power_of_two();
    let width = 100.0 * n as f64 / f64::from(rate);
    if rate < 200 || width <= 1.0 || !samples.iter().all(|x| x.is_finite()) {
        return None;
    }
    let power = with_caches(&mut Caches::default(), || spectrum(samples, n))?;
    let mut result = Ltas::default();
    let scale = 2.0 / (n as f64 * samples.len() as f64);
    // Each FFT bin covers half a bin on either side of its center.
    for band in 0..rate / 200 {
        let lo = f64::from(band) * width;
        let hi = f64::from(band + 1) * width;
        let mut energy = 0.0;
        let first = (lo + 0.5) as usize;
        let last = (hi + 0.5) as usize;
        for (offset, value) in power.get(first..=last)?.iter().enumerate() {
            let x = (first + offset) as f64;
            energy += value * (hi.min(x + 0.5) - lo.max(x - 0.5));
        }
        result.band_power.push(energy * scale);
    }
    let bands = &result.band_power;
    // Retain band 50 (5000-5100 Hz) so parabolic interpolation on band 49
    // sees its right-hand neighbor, while slope fitting stays within 100-5000 Hz.
    let db: Vec<_> = bands
        .iter()
        .take(51)
        .map(|p| 10.0 * libm::log10(p.max(4e-38) / 4e-8))
        .collect();
    if let Some(bands) = bands.first_chunk::<50>() {
        // The 50 Hz lower edge bisects the first band.
        let (lower, upper) = bands.split_at(10);
        let (first, rest) = lower.split_first()?;
        let low = (0.5 * first + sum(rest)) / 9.5;
        let high = mean(upper);
        result.alpha_ratio_db = Some(python_round(
            10.0 * libm::log10(high.max(4e-38) / low.max(4e-38)),
            2,
        ));
        result.hammarberg_index_db = Some(python_round(
            maximum(&db, 0..20)? - maximum(&db, 20..50)?,
            2,
        ));
    }
    let slope_end = db.len().min(50);
    if slope_end >= 11 {
        let octaves: Vec<_> = (1..slope_end)
            .map(|i| libm::log2(100.0 * i as f64 + 50.0))
            .collect();
        let (slope, _) = polyfit_linear(&octaves, db.get(1..slope_end)?).ok()?;
        result.spectral_slope_db_per_oct = Some(python_round(slope, 2));
    }
    Some(result)
}
