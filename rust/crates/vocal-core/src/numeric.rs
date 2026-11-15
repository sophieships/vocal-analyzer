//! NumPy operations the live estimators use, in NumPy's evaluation order.

use core::f64::consts::PI;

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

/// `np.arange(1 - m, m, 2)` mapped through `term(n, m - 1)`, the shape every NumPy
/// cosine window shares; `m == 1` gives `[1.0]`.
fn cosine_window(m: usize, term: impl Fn(f64, f64) -> f64) -> Vec<f64> {
    if m == 1 {
        return vec![1.0];
    }
    let length = m as f64;
    (0..m)
        .map(|index| term((1.0 - length) + 2.0 * index as f64, length - 1.0))
        .collect()
}
