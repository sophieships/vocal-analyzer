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
const BOUNDS: InvalidArgument = InvalidArgument("Invalid companion matrix dimensions");

/// `np.roots(p)`: the roots of `p[0] x**n + ... + p[n]`, one per degree, with a zero
/// root for each trailing zero coefficient. Constants and empty inputs have no roots.
///
/// # Errors
/// Rejects non-finite coefficients or normalization, insufficient space for the matrix
/// or roots, and failures of balancing or QR convergence.
pub fn roots(p: &[f64]) -> Result<Vec<Complex>, InvalidArgument> {
    let mut coefficients = p.iter();
    let Some(&leading) = coefficients.find(|&&c| c != 0.0) else {
        return Ok(Vec::new());
    };
    let rest = coefficients.as_slice();
    let trailing_zeros = rest.iter().rev().take_while(|&&c| c == 0.0).count();
    let (tail, _) = rest.split_at(rest.len() - trailing_zeros);
    if !leading.is_finite() {
        return Err(InvalidArgument("Non-finite leading coefficient"));
    }
    let mut result = Vec::new();
    result
        .try_reserve_exact(rest.len())
        .map_err(|_| InvalidArgument("Insufficient memory for polynomial roots"))?;
    result.resize(rest.len(), Complex::default());
    if !tail.is_empty() {
        let (nonzero, _) = result.split_at_mut(tail.len());
        companion_eigenvalues(leading, tail, nonzero)?;
    }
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
            let (_, later) = x.split_at(lag);
            let (earlier, _) = x.split_at(later.len());
            later
                .iter()
                .zip(earlier)
                .fold(0.0, |acc, (later, earlier)| acc + later * earlier)
        })
        .collect()
}

/// Eigenvalues of `np.roots`'s companion matrix: first row `-p[1:] / p[0]`, ones on the
/// subdiagonal.
fn companion_eigenvalues(
    leading: f64,
    tail: &[f64],
    roots: &mut [Complex],
) -> Result<(), InvalidArgument> {
    let n = tail.len();
    let cells = n
        .checked_mul(n)
        .ok_or(InvalidArgument("Companion matrix is too large"))?;
    let mut h = Vec::new();
    h.try_reserve_exact(cells)
        .map_err(|_| InvalidArgument("Insufficient memory for companion matrix"))?;
    for &coefficient in tail {
        let normalized = -coefficient / leading;
        if !normalized.is_finite() {
            return Err(InvalidArgument("Non-finite companion matrix"));
        }
        h.push(normalized);
    }
    h.resize(cells, 0.0);
    // The subdiagonal starts at row 1, column 0 and advances one row and one column.
    for entry in h.iter_mut().skip(n).step_by(n + 1) {
        *entry = 1.0;
    }
    balance(&mut h, n)?;
    hqr(&mut h, roots)
}

/// EISPACK `balanc` without its permutation step, which never fires on a companion
/// matrix: every row but the first and every column but the last has a subdiagonal one,
/// and the first row's and last column's shared entry is `-p[n] / p[0] != 0`.
fn balance(h: &mut [f64], n: usize) -> Result<(), InvalidArgument> {
    let sqrdx = RADIX * RADIX;
    let mut converged = false;
    while !converged {
        converged = true;
        for i in 0..n {
            // Scaling preserves the companion matrix's sparsity. Only the first
            // row and subdiagonal contribute to the off-diagonal norms.
            let (first, _) = h.split_at(n);
            let r = if i == 0 {
                first.iter().skip(1).map(|v| v.abs()).sum()
            } else {
                h.get(i * n + i - 1).ok_or(BOUNDS)?.abs()
            };
            let mut c = if i == 0 {
                0.0
            } else {
                first.get(i).ok_or(BOUNDS)?.abs()
            };
            if i + 1 < n {
                c += h.get((i + 1) * n + i).ok_or(BOUNDS)?.abs();
            }
            if c == 0.0 || r == 0.0 {
                continue;
            }
            let lower = r / RADIX;
            let mut f = 1.0;
            let s = c + r;
            while c < lower {
                f *= RADIX;
                c *= sqrdx;
            }
            // Summing or scaling finite entries can overflow.
            // Dividing an infinite column norm by the radix would never terminate.
            if !c.is_finite() || !r.is_finite() {
                return Err(InvalidArgument("Cannot balance companion matrix"));
            }
            let upper = r * RADIX;
            while c >= upper {
                f /= RADIX;
                c /= sqrdx;
            }
            let g = 1.0 / f;
            if !f.is_finite() || !g.is_finite() {
                return Err(InvalidArgument("Cannot balance companion matrix"));
            }
            if (c + r) / f < 0.95 * s {
                converged = false;
                for value in h.get_mut(i * n..(i + 1) * n).ok_or(BOUNDS)? {
                    *value *= g;
                }
                for value in h.iter_mut().skip(i).step_by(n) {
                    *value *= f;
                }
            }
        }
    }
    Ok(())
}

/// Adjacent diagonal entries and the two off-diagonal entries between them.
fn diagonal_pair(h: &[f64], n: usize, i: usize) -> Result<[[f64; 2]; 2], InvalidArgument> {
    let (top, bottom) = h.get(i * n..(i + 2) * n).ok_or(BOUNDS)?.split_at(n);
    let pair = |row: &[f64]| row.get(i..)?.first_chunk::<2>().copied();
    Ok([pair(top).ok_or(BOUNDS)?, pair(bottom).ok_or(BOUNDS)?])
}

/// EISPACK `hqr` overwrites the upper Hessenberg matrix. Each deflation fills
/// the last one or two slots of the active prefix, preserving the original stride.
fn hqr(h: &mut [f64], roots: &mut [Complex]) -> Result<(), InvalidArgument> {
    let n = roots.len();
    let mut norm = 0.0;
    for (i, row) in h.chunks_exact(n).enumerate() {
        for value in row.iter().skip(i.saturating_sub(1)) {
            norm += value.abs();
        }
    }
    let mut t = 0.0;
    // The allocation of n² f64 entries bounds both the stride offsets and 30 * n.
    let mut itn = 30 * n;
    let mut active = roots;
    while let Some((last, rest)) = active.split_last_mut() {
        let e = rest.len();
        let mut its = 0;
        loop {
            // Look for a single small subdiagonal element.
            let mut l = e;
            while l > 0 {
                let [[a, _], [b, d]] = diagonal_pair(h, n, l - 1)?;
                let mut s = a.abs() + d.abs();
                if s == 0.0 {
                    s = norm;
                }
                if s + b.abs() == s {
                    break;
                }
                l -= 1;
            }
            if l == e {
                *last = Complex::new(h.get(e * n + e).ok_or(BOUNDS)? + t, 0.0);
                active = rest;
                break;
            }
            let na = e - 1;
            let [[mut y, upper], [lower, mut x]] = diagonal_pair(h, n, na)?;
            let mut w = lower * upper;
            if l == na {
                let (previous, remaining) = rest.split_last_mut().ok_or(BOUNDS)?;
                let p = (y - x) / 2.0;
                let q = p * p + w;
                let zz = q.abs().sqrt();
                let x = x + t;
                if q >= 0.0 {
                    let zz = p + zz.copysign(p);
                    *previous = Complex::new(x + zz, 0.0);
                    *last = Complex::new(if zz == 0.0 { previous.re } else { x - w / zz }, 0.0);
                } else {
                    *previous = Complex::new(x + p, zz);
                    *last = previous.conj();
                }
                active = remaining;
                break;
            }
            if itn == 0 {
                return Err(InvalidArgument("Eigenvalues did not converge"));
            }
            if its == 10 || its == 20 {
                // Exceptional shift.
                t += x;
                for diagonal in h.iter_mut().step_by(n + 1).take(e + 1) {
                    *diagonal -= x;
                }
                let s = lower.abs() + h.get(na * n + na - 1).ok_or(BOUNDS)?.abs();
                x = 0.75 * s;
                y = x;
                w = -0.4375 * s * s;
            }
            its += 1;
            itn -= 1;
            double_shift_step(h, n, l, e, x, y, w)?;
        }
    }
    Ok(())
}

/// One Francis double-shift QR step on rows and columns `l..=e` of `h`, with the shift
/// given by `x`, `y` and `w` as `hqr` forms them.
fn double_shift_step(
    h: &mut [f64],
    n: usize,
    l: usize,
    e: usize,
    x: f64,
    y: f64,
    w: f64,
) -> Result<(), InvalidArgument> {
    let h = h.get_mut(..(e + 1) * n).ok_or(BOUNDS)?;
    let na = e - 1;
    // Look for two consecutive small subdiagonal elements.
    let mut m = e - 2;
    let (mut p, mut q, mut r);
    loop {
        let [[zz, upper], [lower, next]] = diagonal_pair(h, n, m)?;
        let rr = x - zz;
        let ss = y - zz;
        p = (rr * ss - w) / lower + upper;
        q = next - zz - rr - ss;
        r = *h.get((m + 2) * n + m + 1).ok_or(BOUNDS)?;
        let s = p.abs() + q.abs() + r.abs();
        p /= s;
        q /= s;
        r /= s;
        if m == l {
            break;
        }
        let [[prev, _], [below, _]] = diagonal_pair(h, n, m - 1)?;
        let tst1 = p.abs() * (prev.abs() + zz.abs() + next.abs());
        if tst1 + below.abs() * (q.abs() + r.abs()) == tst1 {
            break;
        }
        m -= 1;
    }
    for i in m + 2..=e {
        let row = h.get_mut(i * n..(i + 1) * n).ok_or(BOUNDS)?;
        *row.get_mut(i - 2).ok_or(BOUNDS)? = 0.0;
        if i != m + 2 {
            *row.get_mut(i - 3).ok_or(BOUNDS)? = 0.0;
        }
    }
    for k in m..=na {
        // Apply the reflector to rows k and k+1, and to k+2 until the last step.
        let rows = h.get_mut(k * n..).ok_or(BOUNDS)?;
        let (top, rest) = rows.split_at_mut(n);
        let (middle, rest) = rest.split_at_mut(n);
        let bottom = rest.get_mut(..n);
        // The first vector was scaled by the search above.
        let scale = if k == m {
            None
        } else {
            p = *top.get(k - 1).ok_or(BOUNDS)?;
            q = *middle.get(k - 1).ok_or(BOUNDS)?;
            r = match &bottom {
                Some(row) => *row.get(k - 1).ok_or(BOUNDS)?,
                None => 0.0,
            };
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
            Some(scale) => *top.get_mut(k - 1).ok_or(BOUNDS)? = -s * scale,
            None if l != m => {
                let sub = top.get_mut(k - 1).ok_or(BOUNDS)?;
                *sub = -*sub;
            }
            None => {}
        }
        p += s;
        let xk = p / s;
        let yk = q / s;
        let zk = r / s;
        q /= p;
        r /= p;
        let last_row = e.min(k + 3);
        let a = top.get_mut(k..=e).ok_or(BOUNDS)?;
        let b = middle.get_mut(k..=e).ok_or(BOUNDS)?;
        // A column update starts at column k and advances by the full row stride.
        // Its last chunk contains only the two or three entries being updated.
        if let Some(bottom) = bottom {
            let c = bottom.get_mut(k..=e).ok_or(BOUNDS)?;
            for ((a, b), c) in a.iter_mut().zip(b).zip(c) {
                let p = *a + q * *b + r * *c;
                *a -= p * xk;
                *b -= p * yk;
                *c -= p * zk;
            }
            let columns = h.get_mut(l * n + k..last_row * n + k + 3).ok_or(BOUNDS)?;
            for row in columns.chunks_mut(n) {
                let [a, b, c] = row.first_chunk_mut::<3>().ok_or(BOUNDS)?;
                let p = xk * *a + yk * *b + zk * *c;
                *a -= p;
                *b -= p * q;
                *c -= p * r;
            }
        } else {
            for (a, b) in a.iter_mut().zip(b) {
                let p = *a + q * *b;
                *a -= p * xk;
                *b -= p * yk;
            }
            let columns = h.get_mut(l * n + k..last_row * n + k + 2).ok_or(BOUNDS)?;
            for row in columns.chunks_mut(n) {
                let [a, b] = row.first_chunk_mut::<2>().ok_or(BOUNDS)?;
                let p = xk * *a + yk * *b;
                *a -= p;
                *b -= p * q;
            }
        }
    }
    Ok(())
}
