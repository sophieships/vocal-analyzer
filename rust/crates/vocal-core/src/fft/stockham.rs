//! The mixed-radix Stockham transform: decimation in frequency, natural order in and out.
//!
//! A pass of radix `p` at stride `s` over `n` points, with `m = n / (s p)`, reads for each
//! `k < m` and `q < s` the `p` points `a_j = src[q + s (k + j m)]`, takes their `p`-point
//! transform `b_r = sum_j a_j exp(-2 pi i jr / p)` and writes `b_r exp(-2 pi i s k r / n)`
//! to `dst[q + s (p k + r)]`. The passes run with `s` growing by each radix in turn, and the
//! last one, with `m = 1`, multiplies by no twiddle. The `p`-point transforms are written
//! out for radix 2, 3, 4 and 5; the generic pass sums the pairs `a_j +- a_(p-j)`.

use super::{Complex, InvalidArgument, plan::PRIMES};

const BAD_PASS: InvalidArgument = InvalidArgument("FFT pass does not match the plan");

/// `sqrt(3) / 2`, `sin(2 pi / 3)`, rounded to nearest.
const SIN_THIRD: f64 = 0.866_025_403_784_438_6;
/// cos and sin of `2 pi / 5` and `4 pi / 5`, rounded to nearest.
const COS_FIFTH: f64 = 0.309_016_994_374_947_45;
const COS_TWO_FIFTHS: f64 = -0.809_016_994_374_947_5;
const SIN_FIFTH: f64 = 0.951_056_516_295_153_5;
const SIN_TWO_FIFTHS: f64 = 0.587_785_252_292_473_1;

/// The forward transform of `data` in place through the passes of `radices`.
pub(super) fn transform(
    data: &mut [Complex],
    radices: &[usize],
    twiddles: &[Complex],
) -> Result<(), InvalidArgument> {
    if data.is_empty() || twiddles.len() != data.len() {
        return Err(BAD_PASS);
    }
    let mut scratch = vec![Complex::default(); data.len()];
    let mut stride = 1;
    let mut in_data = true;
    for &radix in radices {
        // Each pass consumes one factor of the remaining length. Every block
        // therefore contains exactly one stride per butterfly output.
        if (radix != 4 && !PRIMES.contains(&radix)) || !(data.len() / stride).is_multiple_of(radix)
        {
            return Err(BAD_PASS);
        }
        if in_data {
            pass(data, &mut scratch, radix, stride, twiddles)?;
        } else {
            pass(&scratch, data, radix, stride, twiddles)?;
        }
        stride *= radix;
        in_data = !in_data;
    }
    if stride != data.len() {
        return Err(BAD_PASS);
    }
    if !in_data {
        data.copy_from_slice(&scratch);
    }
    Ok(())
}

fn pass(
    src: &[Complex],
    dst: &mut [Complex],
    radix: usize,
    stride: usize,
    twiddles: &[Complex],
) -> Result<(), InvalidArgument> {
    match radix {
        2 => small::<2>(src, dst, stride, twiddles, |[a0, a1]| [a0 + a1, a0 - a1]),
        3 => small::<3>(src, dst, stride, twiddles, butterfly3),
        4 => small::<4>(src, dst, stride, twiddles, butterfly4),
        5 => small::<5>(src, dst, stride, twiddles, butterfly5),
        _ => generic(src, dst, radix, stride, twiddles),
    }
}

/// A pass whose `P`-point transform is `butterfly`.
#[inline(always)]
fn small<const P: usize>(
    src: &[Complex],
    dst: &mut [Complex],
    stride: usize,
    twiddles: &[Complex],
    butterfly: impl Fn([Complex; P]) -> [Complex; P],
) -> Result<(), InvalidArgument> {
    let row = src.len() / P;
    for (k, block) in dst.chunks_exact_mut(P * stride).enumerate() {
        let base = stride * k;
        let mut factors = [Complex::default(); P];
        if k != 0 {
            for (r, factor) in factors.iter_mut().enumerate().skip(1) {
                *factor = *twiddles.get(base * r).ok_or(BAD_PASS)?;
            }
        }
        for q in 0..stride {
            let mut inputs = [Complex::default(); P];
            for (j, slot) in inputs.iter_mut().enumerate() {
                *slot = *src.get(base + q + j * row).ok_or(BAD_PASS)?;
            }
            let outputs = butterfly(inputs);
            for (r, (value, factor)) in outputs.into_iter().zip(factors).enumerate() {
                let slot = block.get_mut(r * stride + q).ok_or(BAD_PASS)?;
                *slot = if k == 0 || r == 0 {
                    value
                } else {
                    value * factor
                };
            }
        }
    }
    Ok(())
}

#[inline(always)]
fn butterfly3([a0, a1, a2]: [Complex; 3]) -> [Complex; 3] {
    let sum = a1 + a2;
    let middle = a0 - sum.scale(0.5);
    let turned = (a1 - a2).times_minus_i().scale(SIN_THIRD);
    [a0 + sum, middle + turned, middle - turned]
}

#[inline(always)]
fn butterfly4([a0, a1, a2, a3]: [Complex; 4]) -> [Complex; 4] {
    let (even_sum, even_difference) = (a0 + a2, a0 - a2);
    let (odd_sum, odd_difference) = (a1 + a3, (a1 - a3).times_minus_i());
    [
        even_sum + odd_sum,
        even_difference + odd_difference,
        even_sum - odd_sum,
        even_difference - odd_difference,
    ]
}

#[inline(always)]
fn butterfly5([a0, a1, a2, a3, a4]: [Complex; 5]) -> [Complex; 5] {
    let (sum1, sum2) = (a1 + a4, a2 + a3);
    let (difference1, difference2) = (a1 - a4, a2 - a3);
    let real1 = a0 + sum1.scale(COS_FIFTH) + sum2.scale(COS_TWO_FIFTHS);
    let real2 = a0 + sum1.scale(COS_TWO_FIFTHS) + sum2.scale(COS_FIFTH);
    let turned1 =
        (difference1.scale(SIN_FIFTH) + difference2.scale(SIN_TWO_FIFTHS)).times_minus_i();
    let turned2 =
        (difference1.scale(SIN_TWO_FIFTHS) - difference2.scale(SIN_FIFTH)).times_minus_i();
    [
        a0 + sum1 + sum2,
        real1 + turned1,
        real2 + turned2,
        real2 - turned2,
        real1 - turned1,
    ]
}

/// A pass of odd prime radix `p`: with `t_j = a_j + a_(p-j)` and `d_j = a_j - a_(p-j)` for
/// `j = 1..h`, `h = (p - 1) / 2`, `b_0 = a_0 + t_1 + ... + t_h` and `b_r, b_(p-r) =
/// a_0 + sum_j cos(2 pi jr / p) t_j -+ i sum_j sin(2 pi jr / p) d_j`, the cosines and sines
/// read from the twiddles at multiples of `n / p`.
fn generic(
    src: &[Complex],
    dst: &mut [Complex],
    p: usize,
    stride: usize,
    twiddles: &[Complex],
) -> Result<(), InvalidArgument> {
    // `row` separates the points a pass reads, and `exp(-2 pi i x / p)` is
    // `twiddles[row * x]`.
    let row = src.len() / p;
    let half = (p - 1) / 2;
    let mut pairs = vec![(Complex::default(), Complex::default()); half];
    for (k, block) in dst.chunks_exact_mut(p * stride).enumerate() {
        let base = stride * k;
        for q in 0..stride {
            let point = |j: usize| src.get(base + q + j * row).copied().ok_or(BAD_PASS);
            let first = point(0)?;
            let mut total = first;
            for (index, (sum, difference)) in pairs.iter_mut().enumerate() {
                let j = index + 1;
                let (a, b) = (point(j)?, point(p - j)?);
                *sum = a + b;
                *difference = a - b;
                total = total + *sum;
            }
            *block.get_mut(q).ok_or(BAD_PASS)? = total;
            for r in 1..=half {
                let mut real = first;
                let mut imaginary = Complex::default();
                for (j, &(sum, difference)) in pairs.iter().enumerate() {
                    let root = twiddles.get(row * ((j + 1) * r % p)).ok_or(BAD_PASS)?;
                    real = real + sum.scale(root.re);
                    imaginary = imaginary + difference.scale(-root.im);
                }
                let turned = imaginary.times_minus_i();
                *block.get_mut(r * stride + q).ok_or(BAD_PASS)? = real + turned;
                *block.get_mut((p - r) * stride + q).ok_or(BAD_PASS)? = real - turned;
            }
        }
        if k != 0 {
            for (r, output) in block.chunks_exact_mut(stride).enumerate().skip(1) {
                let weight = *twiddles.get(base * r).ok_or(BAD_PASS)?;
                for value in output {
                    *value = *value * weight;
                }
            }
        }
    }
    Ok(())
}
