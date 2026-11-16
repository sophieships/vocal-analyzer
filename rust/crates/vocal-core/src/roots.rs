//! `np.roots` and the autocorrelation `np.correlate` that the LPC fit uses.
//!
//! `np.roots` takes the eigenvalues of the polynomial's companion matrix with LAPACK's
//! `dgeev` (balancing, then Hessenberg QR). The port balances the same companion matrix
//! with EISPACK `balanc` (LAPACK's radix 2) and runs EISPACK `hqr`, the Francis
//! double-shift QR. Both are backward stable, so the roots agree to rounding, but not in
//! the same order: callers that need an order sort.
//!
//! `np.correlate` over float64 sums each lag with BLAS `ddot`, whose order is the
//! library's; here each lag is a sequential sum.

use crate::InvalidArgument;
use crate::fft::Complex;

const RADIX: f64 = 2.0;

/// `np.roots(p)`: the roots of `p[0] x**n + ... + p[n]`, one per degree, with a zero
/// root for each trailing zero coefficient.
pub fn roots(p: &[f64]) -> Result<Vec<Complex>, InvalidArgument> {
    let Some(first) = p.iter().position(|&c| c != 0.0) else {
        return Ok(Vec::new());
    };
    let last = p.iter().rposition(|&c| c != 0.0).unwrap_or(first);
    let trailing_zeros = p.len() - last - 1;
    let p = &p[first..=last];
    let mut result = if p.len() > 1 {
        companion_eigenvalues(p)?
    } else {
        Vec::new()
    };
    result.extend(std::iter::repeat_n(Complex::new(0.0, 0.0), trailing_zeros));
    Ok(result)
}

/// Lags `0..=max_lag` of `np.correlate(x, x, mode="full")`, which sits at
/// `[len(x) - 1 : len(x) + max_lag]` of the full result; shorter when `x` is.
pub fn autocorrelation(x: &[f64], max_lag: usize) -> Vec<f64> {
    let lags = if x.is_empty() {
        0
    } else {
        max_lag.min(x.len() - 1) + 1
    };
    (0..lags)
        .map(|lag| {
            x[lag..]
                .iter()
                .zip(x)
                .fold(0.0, |acc, (later, earlier)| acc + later * earlier)
        })
        .collect()
}

/// Eigenvalues of `np.roots`'s companion matrix: first row `-p[1:] / p[0]`, ones on the
/// subdiagonal.
fn companion_eigenvalues(p: &[f64]) -> Result<Vec<Complex>, InvalidArgument> {
    let n = p.len() - 1;
    let mut h = vec![0.0; n * n];
    for (j, &coefficient) in p[1..].iter().enumerate() {
        h[j] = -coefficient / p[0];
    }
    for i in 1..n {
        h[i * n + i - 1] = 1.0;
    }
    balance(&mut h, n);
    hqr(&mut h, n)
}

/// EISPACK `balanc` without its permutation step, which never fires on a companion
/// matrix: every row but the first and every column but the last has a subdiagonal one,
/// and the first row's and last column's shared entry is `-p[n] / p[0] != 0`.
fn balance(h: &mut [f64], n: usize) {
    let sqrdx = RADIX * RADIX;
    let mut converged = false;
    while !converged {
        converged = true;
        for i in 0..n {
            let mut c = 0.0;
            let mut r = 0.0;
            for j in (0..n).filter(|&j| j != i) {
                c += h[j * n + i].abs();
                r += h[i * n + j].abs();
            }
            if c == 0.0 || r == 0.0 {
                continue;
            }
            let mut g = r / RADIX;
            let mut f = 1.0;
            let s = c + r;
            while c < g {
                f *= RADIX;
                c *= sqrdx;
            }
            g = r * RADIX;
            while c >= g {
                f /= RADIX;
                c /= sqrdx;
            }
            if (c + r) / f < 0.95 * s {
                converged = false;
                let g = 1.0 / f;
                for j in 0..n {
                    h[i * n + j] *= g;
                }
                for j in 0..n {
                    h[j * n + i] *= f;
                }
            }
        }
    }
}

/// EISPACK `hqr`: the eigenvalues of the upper Hessenberg `h` (row-major, `n` by `n`),
/// which it overwrites, in the order they deflate.
fn hqr(h: &mut [f64], n: usize) -> Result<Vec<Complex>, InvalidArgument> {
    let at = |i: usize, j: usize| i * n + j;
    let mut wr = vec![0.0; n];
    let mut wi = vec![0.0; n];
    let mut norm = 0.0;
    for i in 0..n {
        for j in i.saturating_sub(1)..n {
            norm += h[at(i, j)].abs();
        }
    }
    let mut t = 0.0;
    let mut itn = 30 * n;
    // `en` counts the rows still active, so the active block is rows `0..en`.
    let mut en = n;
    while en > 0 {
        let e = en - 1;
        let mut its = 0;
        loop {
            // Look for a single small subdiagonal element.
            let mut l = e;
            while l > 0 {
                let mut s = h[at(l - 1, l - 1)].abs() + h[at(l, l)].abs();
                if s == 0.0 {
                    s = norm;
                }
                if s + h[at(l, l - 1)].abs() == s {
                    break;
                }
                l -= 1;
            }
            let mut x = h[at(e, e)];
            if l == e {
                wr[e] = x + t;
                wi[e] = 0.0;
                en -= 1;
                break;
            }
            let na = e - 1;
            let mut y = h[at(na, na)];
            let mut w = h[at(e, na)] * h[at(na, e)];
            if l == na {
                let p = (y - x) / 2.0;
                let q = p * p + w;
                let zz = q.abs().sqrt();
                let x = x + t;
                if q >= 0.0 {
                    let zz = p + zz.copysign(p);
                    wr[na] = x + zz;
                    wr[e] = if zz == 0.0 { wr[na] } else { x - w / zz };
                    wi[na] = 0.0;
                    wi[e] = 0.0;
                } else {
                    wr[na] = x + p;
                    wr[e] = x + p;
                    wi[na] = zz;
                    wi[e] = -zz;
                }
                en -= 2;
                break;
            }
            if itn == 0 {
                return Err(InvalidArgument("Eigenvalues did not converge"));
            }
            if its == 10 || its == 20 {
                // Exceptional shift.
                t += x;
                for i in 0..=e {
                    h[at(i, i)] -= x;
                }
                let s = h[at(e, na)].abs() + h[at(na, na - 1)].abs();
                x = 0.75 * s;
                y = x;
                w = -0.4375 * s * s;
            }
            its += 1;
            itn -= 1;
            double_shift_step(h, n, l, e, x, y, w);
        }
    }
    Ok(wr
        .into_iter()
        .zip(wi)
        .map(|(re, im)| Complex::new(re, im))
        .collect())
}

/// One Francis double-shift QR step on rows and columns `l..=e` of `h`, with the shift
/// given by `x`, `y` and `w` as `hqr` forms them.
fn double_shift_step(h: &mut [f64], n: usize, l: usize, e: usize, x: f64, y: f64, w: f64) {
    let at = |i: usize, j: usize| i * n + j;
    let na = e - 1;
    // Look for two consecutive small subdiagonal elements.
    let mut m = e - 2;
    let (mut p, mut q, mut r);
    loop {
        let zz = h[at(m, m)];
        let rr = x - zz;
        let ss = y - zz;
        p = (rr * ss - w) / h[at(m + 1, m)] + h[at(m, m + 1)];
        q = h[at(m + 1, m + 1)] - zz - rr - ss;
        r = h[at(m + 2, m + 1)];
        let s = p.abs() + q.abs() + r.abs();
        p /= s;
        q /= s;
        r /= s;
        if m == l {
            break;
        }
        let tst1 = p.abs() * (h[at(m - 1, m - 1)].abs() + zz.abs() + h[at(m + 1, m + 1)].abs());
        if tst1 + h[at(m, m - 1)].abs() * (q.abs() + r.abs()) == tst1 {
            break;
        }
        m -= 1;
    }
    for i in m + 2..=e {
        h[at(i, i - 2)] = 0.0;
        if i != m + 2 {
            h[at(i, i - 3)] = 0.0;
        }
    }
    for k in m..=na {
        let notlas = k != na;
        // The reflector's scale; the first step's vector was scaled by the search above.
        let scale = if k == m {
            None
        } else {
            p = h[at(k, k - 1)];
            q = h[at(k + 1, k - 1)];
            r = if notlas { h[at(k + 2, k - 1)] } else { 0.0 };
            let scale = p.abs() + q.abs() + r.abs();
            if scale == 0.0 {
                continue;
            }
            p /= scale;
            q /= scale;
            r /= scale;
            Some(scale)
        };
        let s = (p * p + q * q + r * r).sqrt().copysign(p);
        match scale {
            Some(scale) => h[at(k, k - 1)] = -s * scale,
            None if l != m => h[at(k, k - 1)] = -h[at(k, k - 1)],
            None => {}
        }
        p += s;
        let xk = p / s;
        let yk = q / s;
        let zk = r / s;
        q /= p;
        r /= p;
        let last_row = e.min(k + 3);
        if notlas {
            for j in k..=e {
                let p = h[at(k, j)] + q * h[at(k + 1, j)] + r * h[at(k + 2, j)];
                h[at(k, j)] -= p * xk;
                h[at(k + 1, j)] -= p * yk;
                h[at(k + 2, j)] -= p * zk;
            }
            for i in l..=last_row {
                let p = xk * h[at(i, k)] + yk * h[at(i, k + 1)] + zk * h[at(i, k + 2)];
                h[at(i, k)] -= p;
                h[at(i, k + 1)] -= p * q;
                h[at(i, k + 2)] -= p * r;
            }
        } else {
            for j in k..=e {
                let p = h[at(k, j)] + q * h[at(k + 1, j)];
                h[at(k, j)] -= p * xk;
                h[at(k + 1, j)] -= p * yk;
            }
            for i in l..=last_row {
                let p = xk * h[at(i, k)] + yk * h[at(i, k + 1)];
                h[at(i, k)] -= p;
                h[at(i, k + 1)] -= p * q;
            }
        }
    }
}
