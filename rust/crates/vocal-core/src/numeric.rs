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
    if n < 8 {
        let mut total = 0.0;
        for &value in values {
            total += value;
        }
        total
    } else if n <= 128 {
        let mut partial = [0.0; 8];
        partial.copy_from_slice(&values[..8]);
        let blocked = n - n % 8;
        let mut index = 8;
        while index < blocked {
            for (lane, sum) in partial.iter_mut().enumerate() {
                *sum += values[index + lane];
            }
            index += 8;
        }
        let mut total = ((partial[0] + partial[1]) + (partial[2] + partial[3]))
            + ((partial[4] + partial[5]) + (partial[6] + partial[7]));
        for &value in &values[blocked..] {
            total += value;
        }
        total
    } else {
        let half = n / 2;
        let split = half - half % 8;
        pairwise_sum(&values[..split]) + pairwise_sum(&values[split..])
    }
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
    let half = sorted.len() / 2;
    if sorted.len() % 2 == 1 {
        mean(&sorted[half..=half])
    } else {
        mean(&sorted[half - 1..=half])
    }
}

/// `np.percentile(values, percents)` with NumPy's default `linear` method, one result per
/// percent; all NaN when `values` holds a NaN.
pub fn percentile(values: &[f64], percents: &[f64]) -> Result<Vec<f64>, InvalidArgument> {
    if percents
        .iter()
        .any(|percent| !(0.0..=100.0).contains(percent))
    {
        return Err(InvalidArgument("Percentiles must be in the range [0, 100]"));
    }
    if values.is_empty() {
        return Err(InvalidArgument(
            "cannot take a percentile of an empty array",
        ));
    }
    if values.iter().any(|value| value.is_nan()) {
        return Ok(vec![f64::NAN; percents.len()]);
    }
    let sorted = sorted(values);
    let last = sorted.len() - 1;
    Ok(percents
        .iter()
        .map(|percent| {
            let virtual_index = last as f64 * (percent / 100.0);
            // `_get_indexes`: an index at or past the last element takes the last element
            // twice, with the previous index set to -1 before gamma is computed.
            let (previous, next, previous_index) = if virtual_index >= last as f64 {
                (last, last, -1.0)
            } else {
                let floor = virtual_index.floor();
                (floor as usize, floor as usize + 1, floor)
            };
            lerp(
                sorted[previous],
                sorted[next],
                virtual_index - previous_index,
            )
        })
        .collect())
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
