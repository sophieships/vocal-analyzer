use super::{STEP, shift};
use vocal_core::numeric::median;

type Curve = [f64; 57];
const RADIUS: usize = 6;
const MIN_EXTRA_MSE: f64 = 0.25; // dB²

fn block_excess(rows: &[Curve]) -> Curve {
    let mse: Curve = std::array::from_fn(|i| {
        rows.iter().map(|row| row[i] * row[i]).sum::<f64>() / rows.len() as f64
    });
    let best = mse.iter().copied().reduce(f64::min).unwrap();
    mse.map(|error| error - best)
}

/// Estimate the natural-log shift from matched frames' RMS residuals in dB, in time order.
pub(super) fn decide(loss: &[Curve]) -> Result<f64, &'static str> {
    let n = loss.len();
    if n < 15 {
        return Err("short");
    }
    if loss.iter().flatten().any(|&x| !x.is_finite() || x < 0.0) {
        return Err("invalid");
    }

    // Spread any leftover frames across the roughly 100 ms blocks.
    let count = n / 5;
    let blocks: Vec<_> = (0..count)
        .map(|i| block_excess(&loss[i * n / count..(i + 1) * n / count]))
        .collect();
    let curve: Curve =
        std::array::from_fn(|i| median(&blocks.iter().map(|block| block[i]).collect::<Vec<_>>()));
    let best = curve.iter().copied().reduce(f64::min).unwrap();
    let first = curve.iter().position(|&x| x == best).unwrap();
    let plausible: Vec<_> = (0..curve.len())
        .filter(|&i| curve[i] <= best + MIN_EXTRA_MSE)
        .collect();
    if plausible.len() == curve.len() {
        return Err("flat");
    }
    let last = curve.iter().rposition(|&x| x == best).unwrap();
    if first == 0 || last + 1 == curve.len() {
        return Err("boundary");
    }

    // Double the indices to retain a half-step center when the pair is reversed.
    let far = |i: usize| (2 * i).abs_diff(first + last) >= 2 * RADIUS;
    if last - first >= RADIUS || plausible.iter().copied().any(far) {
        let contiguous = plausible.windows(2).all(|pair| pair[1] == pair[0] + 1);
        return Err(if contiguous { "flat" } else { "ambiguous" });
    }
    let agreeing = blocks
        .iter()
        .filter(|block| !block.iter().enumerate().any(|(i, &x)| x == 0.0 && far(i)))
        .count();
    if 3 * agreeing < 2 * count {
        return Err("disagreement");
    }

    if first != last {
        return Ok((shift(first) + shift(last)) / 2.0);
    }
    let left = curve[first - 1] - best;
    let right = curve[first + 1] - best;
    let offset = 0.5 * (left - right) / (left + right);
    Ok(shift(first) + offset * STEP)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn interpolation_and_narrow_ties_reverse_exactly() {
        for (minimum, expected) in [(30.25, 0.01125), (30.5, 0.0125)] {
            let mut row: Curve = std::array::from_fn(|i| (i as f64 - minimum).abs());
            assert_eq!(decide(&[row; 15]), Ok(expected));
            row.reverse();
            assert_eq!(decide(&[row; 15]), Ok(-expected));
        }
    }

    #[test]
    fn plausible_candidates_at_the_margin_can_be_separate_or_contiguous() {
        let mut row = [1.0; 57];
        row[28] = 0.0;
        row[34] = 0.5;
        assert_eq!(decide(&[row; 15]), Err("ambiguous"));
        row[29..34].fill(0.5);
        assert_eq!(decide(&[row; 15]), Err("flat"));
    }

    #[test]
    fn blocks_with_distant_ties_do_not_vote() {
        let mut row = [1.0; 57];
        row[28] = 0.0;
        let mut rows = [row; 20];
        for frame in &mut rows[10..15] {
            frame[22] = 0.0;
        }
        for frame in &mut rows[15..] {
            frame[34] = 0.0;
        }
        assert_eq!(decide(&rows[..15]), Ok(0.0));
        assert_eq!(decide(&rows), Err("disagreement"));
    }

    #[test]
    fn seventeen_frames_form_blocks_of_five_six_and_six() {
        let mut rows = [[1.0; 57]; 17];
        for row in &mut rows {
            row[28] = 0.0;
            row[34] = 0.0;
        }
        rows[10][34] = 2.0;
        rows[16][34] = 2.0;
        assert_eq!(decide(&rows), Ok(0.0));
    }
}
