//! The mixed-radix Stockham transform: decimation in frequency, natural order in and out.
//!
//! A pass of radix `p` at stride `s` over `n` points, with `m = n / (s p)`, reads for each
//! `k < m` and `q < s` the `p` points `a_j = src[q + s (k + j m)]`, takes their `p`-point
//! transform `b_r = sum_j a_j exp(-2 pi i jr / p)` and writes `b_r exp(-2 pi i s k r / n)`
//! to `dst[q + s (p k + r)]`. The passes run with `s` growing by each radix in turn, and the
//! last one, with `m = 1`, multiplies by no twiddle. The `p`-point transforms are written
//! out for radix 2, 3, 4 and 5; the generic pass sums the pairs `a_j +- a_(p-j)`.

use super::Complex;

/// `sqrt(3) / 2`, `sin(2 pi / 3)`, rounded to nearest.
const SIN_THIRD: f64 = 0.866_025_403_784_438_6;
/// cos and sin of `2 pi / 5` and `4 pi / 5`, rounded to nearest.
const COS_FIFTH: f64 = 0.309_016_994_374_947_45;
const COS_TWO_FIFTHS: f64 = -0.809_016_994_374_947_5;
const SIN_FIFTH: f64 = 0.951_056_516_295_153_5;
const SIN_TWO_FIFTHS: f64 = 0.587_785_252_292_473_1;

/// The forward transform of `data` in place through the passes of `radices`.
pub(super) fn transform(data: &mut [Complex], radices: &[usize], twiddles: &[Complex]) {
    let mut scratch = vec![Complex::default(); data.len()];
    let mut stride = 1;
    let mut in_data = true;
    for &radix in radices {
        if in_data {
            pass(data, &mut scratch, radix, stride, twiddles);
        } else {
            pass(&scratch, data, radix, stride, twiddles);
        }
        stride *= radix;
        in_data = !in_data;
    }
    if !in_data {
        data.copy_from_slice(&scratch);
    }
}

fn pass(src: &[Complex], dst: &mut [Complex], radix: usize, stride: usize, twiddles: &[Complex]) {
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
) {
    let row = src.len() / P;
    for (k, block) in dst.chunks_exact_mut(P * stride).enumerate() {
        let base = stride * k;
        let inputs: [&[Complex]; P] = core::array::from_fn(|j| &src[base + j * row..][..stride]);
        if k == 0 {
            for q in 0..stride {
                let outputs = butterfly(core::array::from_fn(|j| inputs[j][q]));
                for (r, value) in outputs.into_iter().enumerate() {
                    block[r * stride + q] = value;
                }
            }
            continue;
        }
        let factors: [Complex; P] = core::array::from_fn(|r| twiddles[base * r]);
        for q in 0..stride {
            let outputs = butterfly(core::array::from_fn(|j| inputs[j][q]));
            block[q] = outputs[0];
            for r in 1..P {
                block[r * stride + q] = outputs[r] * factors[r];
            }
        }
    }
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
fn generic(src: &[Complex], dst: &mut [Complex], p: usize, stride: usize, twiddles: &[Complex]) {
    // `row` separates the points a pass reads, and `exp(-2 pi i x / p)` is
    // `twiddles[row * x]`.
    let row = src.len() / p;
    let half = (p - 1) / 2;
    let mut sums = vec![Complex::default(); half];
    let mut differences = vec![Complex::default(); half];
    let mut outputs = vec![Complex::default(); p];
    for (k, block) in dst.chunks_exact_mut(p * stride).enumerate() {
        let base = stride * k;
        for q in 0..stride {
            let point = |j: usize| src[base + q + j * row];
            let first = point(0);
            let mut total = first;
            for j in 1..=half {
                let (low, high) = (point(j), point(p - j));
                sums[j - 1] = low + high;
                differences[j - 1] = low - high;
                total = total + sums[j - 1];
            }
            outputs[0] = total;
            for r in 1..=half {
                let mut real = first;
                let mut imaginary = Complex::default();
                for j in 1..=half {
                    let root = twiddles[row * (j * r % p)];
                    real = real + sums[j - 1].scale(root.re);
                    imaginary = imaginary + differences[j - 1].scale(-root.im);
                }
                let turned = imaginary.times_minus_i();
                outputs[r] = real + turned;
                outputs[p - r] = real - turned;
            }
            block[q] = outputs[0];
            for r in 1..p {
                block[r * stride + q] = if k == 0 {
                    outputs[r]
                } else {
                    outputs[r] * twiddles[base * r]
                };
            }
        }
    }
}
