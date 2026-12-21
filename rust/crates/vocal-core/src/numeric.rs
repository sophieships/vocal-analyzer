//! NumPy operations the live estimators use, in NumPy's evaluation order.
//!
//! Every function takes float64 values, the dtype of all its call sites in
//! `src/vocal_analyzer/realtime/`. The reductions over a contiguous array match NumPy bit
//! for bit; the windows match it to the last bit of `cos`, and `polyfit_linear` to the
//! rounding of a least-squares solve. Python's and NumPy's roundings are in `rounding`.

use core::f64::consts::PI;

use crate::InvalidArgument;
use crate::memo::cached;

/// `np.sum` of a contiguous float64 array: the reduction starts at `0.0` and adds NumPy's
/// pairwise sum (`pairwise_sum_DOUBLE`), which keeps eight partial sums up to 128
/// elements and splits longer runs in two at a multiple of eight.
pub fn sum(values: &[f64]) -> f64 {
    0.0 + pairwise_sum(values)
}

fn pairwise_sum(values: &[f64]) -> f64 {
    let n = values.len();
    if n > 128 {
        let half = n / 2;
        let (left, right) = values.split_at(half - half % 8);
        return pairwise_sum(left) + pairwise_sum(right);
    }
    let (blocks, remainder) = values.as_chunks::<8>();
    let Some((&first, blocks)) = blocks.split_first() else {
        return values.iter().fold(0.0, |acc, value| acc + value);
    };
    let mut partial = first;
    for block in blocks {
        for (lane, value) in partial.iter_mut().zip(block) {
            *lane += value;
        }
    }
    let [a, b, c, d, e, f, g, h] = partial;
    let total = ((a + b) + (c + d)) + ((e + f) + (g + h));
    remainder.iter().fold(total, |acc, value| acc + value)
}

/// `np.mean` of a contiguous float64 array: `sum / n`, NaN for an empty array.
pub fn mean(values: &[f64]) -> f64 {
    sum(values) / values.len() as f64
}

/// `np.std` with `ddof=0`: the mean, then the mean of the squared deviations, then the
/// square root.
pub fn std(values: &[f64]) -> f64 {
    let center = mean(values);
    let squared: Vec<f64> = values
        .iter()
        .map(|value| {
            let deviation = value - center;
            deviation * deviation
        })
        .collect();
    (sum(&squared) / values.len() as f64).sqrt()
}

/// `np.median`: the middle value, or `np.mean` of the two middle values; NaN when the
/// array is empty or holds a NaN.
pub fn median(values: &[f64]) -> f64 {
    if values.is_empty() || values.iter().any(|value| value.is_nan()) {
        return f64::NAN;
    }
    let sorted = sorted(values);
    // Keep the mean even for one value so a median of -0.0 has NumPy's positive sign.
    let width = if sorted.len().is_multiple_of(2) { 2 } else { 1 };
    let (_, upper) = sorted.split_at((sorted.len() - width) / 2);
    let (middle, _) = upper.split_at(width);
    mean(middle)
}

/// `np.percentile(values, percents)` with NumPy's default `linear` method, one result per
/// percent; all NaN when `values` holds a NaN.
///
/// # Errors
/// Rejects an empty sample or a percentile outside the closed interval `[0, 100]`, including NaN.
pub fn percentile(values: &[f64], percents: &[f64]) -> Result<Vec<f64>, InvalidArgument> {
    if percents
        .iter()
        .any(|percent| !(0.0..=100.0).contains(percent))
    {
        return Err(InvalidArgument("Percentiles must be in the range [0, 100]"));
    }
    if values.iter().any(|value| value.is_nan()) {
        return Ok(vec![f64::NAN; percents.len()]);
    }
    let sorted = sorted(values);
    let (&maximum, lower) = sorted.split_last().ok_or(InvalidArgument(
        "cannot take a percentile of an empty array",
    ))?;
    let last = lower.len();
    let mut result = Vec::with_capacity(percents.len());
    for &percent in percents {
        let index = last as f64 * (percent / 100.0);
        // NumPy uses the last value twice and a previous index of -1 at the
        // upper endpoint. Keep the interpolation for infinities and signed zero.
        let (a, b, previous) = if index >= last as f64 {
            (maximum, maximum, -1.0)
        } else {
            let floor = index.floor();
            let &[a, b] = sorted
                .get(floor as usize..)
                .and_then(|tail| tail.first_chunk::<2>())
                .ok_or(InvalidArgument("invalid percentile interval"))?;
            (a, b, floor)
        };
        result.push(lerp(a, b, index - previous));
    }
    Ok(result)
}

/// NumPy's `_lerp`, which interpolates from the far end when `t >= 0.5`.
fn lerp(a: f64, b: f64, t: f64) -> f64 {
    let difference = b - a;
    if t >= 0.5 {
        b - difference * (1.0 - t)
    } else {
        a + difference * t
    }
}

fn sorted(values: &[f64]) -> Vec<f64> {
    let mut sorted = values.to_vec();
    sorted.sort_by(f64::total_cmp);
    sorted
}

/// `np.polyfit(x, y, deg=1)` as `(slope, intercept)`, by the centered closed form of the
/// least-squares line. NumPy solves the same problem by SVD, so the two agree to the
/// rounding of a least-squares solve. `x` must hold two distinct values.
///
/// # Errors
/// Rejects unequal lengths and fewer than two pairs.
pub fn polyfit_linear(x: &[f64], y: &[f64]) -> Result<(f64, f64), InvalidArgument> {
    if x.len() != y.len() {
        return Err(InvalidArgument("expected x and y to have same length"));
    }
    if x.len() < 2 {
        return Err(InvalidArgument("polyfit_linear needs at least two points"));
    }
    let x_mean = mean(x);
    let y_mean = mean(y);
    let x_deviations: Vec<f64> = x.iter().map(|value| value - x_mean).collect();
    let products: Vec<f64> = x_deviations
        .iter()
        .zip(y)
        .map(|(deviation, value)| deviation * (value - y_mean))
        .collect();
    let squares: Vec<f64> = x_deviations
        .iter()
        .map(|deviation| deviation * deviation)
        .collect();
    let slope = sum(&products) / sum(&squares);
    Ok((slope, y_mean - slope * x_mean))
}

/// `np.fft.rfftfreq(n, d)`: `k * (1.0 / (n * d))` for `k` in `0..=n / 2`.
pub fn rfftfreq(n: usize, d: f64) -> Vec<f64> {
    let spacing = 1.0 / (n as f64 * d);
    (0..=n / 2).map(|index| index as f64 * spacing).collect()
}

/// `np.sinc`: `sin(pi x) / (pi x)`, with `x = 0` replaced by `1e-20`.
pub fn sinc(x: f64) -> f64 {
    let y = PI * if x == 0.0 { 1.0e-20 } else { x };
    libm::sin(y) / y
}

/// `np.blackman(m)`.
pub fn blackman(m: usize) -> Vec<f64> {
    cosine_window(m, |n, denominator| {
        0.42 + 0.5 * libm::cos(PI * n / denominator) + 0.08 * libm::cos(2.0 * PI * n / denominator)
    })
}

/// `np.hanning(m)`.
pub fn hanning(m: usize) -> Vec<f64> {
    cached(
        |caches| &mut caches.hanning,
        m,
        || {
            cosine_window(m, |n, denominator| {
                0.5 + 0.5 * libm::cos(PI * n / denominator)
            })
        },
    )
    .to_vec()
}

/// `np.hamming(m)`.
pub fn hamming(m: usize) -> Vec<f64> {
    cached(
        |caches| &mut caches.hamming,
        m,
        || {
            cosine_window(m, |n, denominator| {
                0.54 + 0.46 * libm::cos(PI * n / denominator)
            })
        },
    )
    .to_vec()
}

/// `np.arange(1 - m, m, 2)` mapped through `term(n, m - 1)`, the shape every NumPy
/// cosine window shares; `m == 1` gives `[1.0]` and `m == 0` an empty window.
fn cosine_window(m: usize, term: impl Fn(f64, f64) -> f64) -> Vec<f64> {
    if m == 1 {
        return vec![1.0];
    }
    let length = m as f64;
    (0..m)
        .map(|index| term((1.0 - length) + 2.0 * index as f64, length - 1.0))
        .collect()
}
