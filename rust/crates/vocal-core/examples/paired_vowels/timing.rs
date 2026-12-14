//! Match held vowels by elapsed time, independently of the resonance estimate.
use super::Frame;
use vocal_core::numeric::median;

const MIN_PAIRS: usize = 15; // 300 ms at a 20 ms hop

fn voiced(frame: &Frame) -> Option<f64> {
    frame.pitch.filter(|hz| hz.is_finite() && *hz > 0.0)
}

fn finite_spectrum(frame: &Frame) -> bool {
    frame
        .spectrum
        .as_ref()
        .is_some_and(|bins| bins.iter().all(|x| x.is_finite()))
}

fn span(indices: &[usize]) -> usize {
    indices[indices.len() - 1] - indices[0]
}

fn grid(indices: &[usize], intervals: usize) -> impl Iterator<Item = usize> {
    let step = span(indices) as f64 / intervals as f64;
    // Round offsets before adding the onset so padding cannot change a half-frame tie.
    (0..=intervals).map(move |k| indices[0] + (k as f64 * step).round_ties_even() as usize)
}

pub(super) fn align(a: &[Frame], b: &[Frame]) -> Vec<(usize, usize)> {
    let [fa, fb] = [a, b].map(|frames| frames.iter().filter_map(voiced).collect::<Vec<_>>());
    let required = MIN_PAIRS.max(fa.len().max(fb.len()).div_ceil(2));
    if fa.len().min(fb.len()) < required {
        return Vec::new();
    }
    let semitone = libm::exp2(1.0 / 12.0);
    let near = |x: f64, y: f64| x.max(y) <= x.min(y) * semitone + 1e-9;
    let (ma, mb) = (median(&fa), median(&fb));
    if !near(ma, mb) {
        return Vec::new();
    }
    let on_note = |frame: &Frame| voiced(frame).filter(|&hz| near(hz, ma) && near(hz, mb));
    let [ia, ib] = [a, b].map(|frames| {
        frames
            .iter()
            .enumerate()
            .filter_map(|(i, frame)| on_note(frame).map(|_| i))
            .collect::<Vec<_>>()
    });
    if ia.len().min(ib.len()) < required {
        return Vec::new();
    }

    // Map the full spans first. An interior gap must not move later pairs.
    let intervals = span(&ia).min(span(&ib));
    let pairs: Vec<_> = grid(&ia, intervals)
        .zip(grid(&ib, intervals))
        .filter(|&(i, j)| {
            on_note(&a[i])
                .zip(on_note(&b[j]))
                .is_some_and(|(x, y)| near(x, y))
                && finite_spectrum(&a[i])
                && finite_spectrum(&b[j])
        })
        .collect();
    if pairs.len() < required {
        return Vec::new();
    }
    pairs
}

#[cfg(test)]
mod tests {
    use super::*;

    fn hold(len: usize, hz: f64) -> Vec<Frame> {
        (0..len)
            .map(|_| Frame {
                pitch: Some(hz),
                spectrum: Some([0.0; 161]),
            })
            .collect()
    }

    #[test]
    fn elapsed_grid_preserves_gaps_and_rounds_offsets_before_adding_padding() {
        let mut a = hold(17, 200.0);
        let mut b = hold(26, 200.0);
        a[8] = Frame {
            pitch: None,
            spectrum: None,
        };
        b[0] = Frame {
            pitch: None,
            spectrum: None,
        };
        let pairs = align(&a, &b);
        assert_eq!(pairs.len(), 16);
        assert_eq!(pairs[..4], [(0, 1), (1, 3), (2, 4), (3, 5)]);
        assert_eq!(pairs[7..9], [(7, 11), (9, 15)]);
        assert_eq!(pairs[15], (16, 25));
    }

    #[test]
    fn requires_fifteen_pairs_and_half_the_larger_voiced_count() {
        let a = hold(15, 200.0);
        let b = hold(31, 200.0);
        assert!(align(&a[..14], &a).is_empty());
        assert_eq!(align(&a, &b[..30]).len(), 15);
        assert!(align(&a, &b).is_empty());
    }

    #[test]
    fn includes_the_semitone_boundary_in_both_orders() {
        let a = hold(15, 200.0);
        let b = hold(15, 211.892618872);
        assert_eq!(align(&a, &b).len(), 15);
        assert_eq!(align(&b, &a).len(), 15);
        assert!(align(&a, &hold(15, 211.893)).is_empty());
    }

    #[test]
    fn counts_only_pitch_matched_pairs_with_finite_spectra() {
        let mut a = hold(16, 200.0);
        let mut b = hold(16, 200.0);
        a[3].pitch = Some(190.0);
        b[3].pitch = Some(210.0);
        assert_eq!(align(&a, &b).len(), 15);
        b[7].spectrum.as_mut().unwrap()[160] = f64::NAN;
        assert!(align(&a, &b).is_empty());
    }
}
