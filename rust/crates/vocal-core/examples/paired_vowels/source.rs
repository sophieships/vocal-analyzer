//! Paired log spectra after fitting out differences in gain, tilt and curvature.
use std::array::from_fn;

// The largest half-shift spans 3.74 bins. Reserve the outer cubic tap too.
const PAD: usize = 5;
const WIDTH: usize = 161 - 2 * PAD;

struct Kernel {
    start: usize,
    weights: [f64; 4],
}

impl Kernel {
    fn new(offset: f64) -> Self {
        let left = offset.floor() - 1.0;
        let weights = from_fn(|i| {
            let d = (offset - (left + i as f64)).abs();
            if d <= 1.0 {
                1.0 + d * d * (1.5 * d - 2.5)
            } else {
                0.5 * (2.0 - d) * (2.0 - d) * (1.0 - d)
            }
        });
        Self {
            start: (PAD as f64 + left) as usize,
            weights,
        }
    }

    fn samples(&self, spectrum: &[f64; 161]) -> impl Iterator<Item = f64> {
        let [a, b, c, d] = self.weights;
        spectrum[self.start..self.start + WIDTH + 3]
            .array_windows::<4>()
            .map(move |&[w, x, y, z]| a * w + b * x + c * y + d * z)
    }
}

pub(super) struct Comparison {
    kernels: [Kernel; 57],
}

impl Comparison {
    pub(super) fn new() -> Self {
        let log_step = libm::log(5000.0 / 250.0) / 160.0;
        Self {
            kernels: from_fn(|i| Kernel::new(super::shift(i) / (2.0 * log_step))),
        }
    }

    /// RMS error in dB. A positive shift places B higher in frequency.
    pub(super) fn costs(&self, a: &[f64; 161], b: &[f64; 161]) -> [f64; 57] {
        from_fn(|i| {
            let left = self.kernels[56 - i].samples(a);
            let right = self.kernels[i].samples(b);
            residual_rms(left.zip(right).map(|(x, y)| y - x))
        })
    }
}

fn residual_rms(differences: impl Iterator<Item = f64>) -> f64 {
    // On a centered integer grid, 1, x and x² − mean(x²) are orthogonal.
    const N: f64 = WIDTH as f64;
    const MEAN_X2: f64 = (N * N - 1.0) / 12.0;
    const VAR_X2: f64 = (N * N - 4.0) * MEAN_X2 / 15.0;
    let mut diff = [0.0; WIDTH];
    let (mut gain, mut tilt, mut curvature) = (0.0, 0.0, 0.0);
    for (i, value) in differences.enumerate() {
        let x = i as f64 - (N - 1.0) / 2.0;
        diff[i] = value;
        gain += value;
        tilt += value * x;
        curvature += value * (x * x - MEAN_X2);
    }
    gain /= N;
    tilt /= N * MEAN_X2;
    curvature /= N * VAR_X2;

    // Score the residual directly to retain precision for nearly identical pairs.
    let mut energy = 0.0;
    for (i, value) in diff.iter().enumerate() {
        let x = i as f64 - (N - 1.0) / 2.0;
        let error = value - (gain + tilt * x + curvature * (x * x - MEAN_X2));
        energy += error * error;
    }
    libm::sqrt(energy / N)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn recovers_shift_despite_quadratic_drift_and_reverses_on_swap() {
        let grid: [f64; 161] = from_fn(|i| i as f64 * libm::log(20.0) / 160.0);
        let a = grid.map(|x| 10.0 * libm::sin(8.0 * x));
        let b = grid.map(|x| 10.0 * libm::sin(8.0 * (x - 0.075)) + 3.0 - 2.0 * x + x * x);
        let comparison = Comparison::new();
        let costs = comparison.costs(&a, &b);
        assert!(costs.iter().all(|&cost| cost >= costs[43]));
        assert!((costs[43] - 2.20411793063e-5).abs() < 1e-12);
        assert!((costs[28] - 4.121187055462337).abs() < 1e-12);
        let mut reversed = comparison.costs(&b, &a);
        reversed.reverse();
        assert_eq!(costs, reversed);
    }
}
