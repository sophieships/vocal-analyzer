use super::*;

/// Keep the union of both rails, including the case where their tolerances overlap.
///
/// # Errors
/// Propagates a clipping counter overflow.
pub fn estimate_clipping_fraction(x: &[f64], rate: f64) -> Result<f64, InvalidArgument> {
    let rails = [
        x.iter().copied().fold(f64::INFINITY, f64::min),
        x.iter().copied().fold(f64::NEG_INFINITY, f64::max),
    ];
    let [count, ..] = clipping_block(x, rate, rails, [0; 4])?;
    Ok(round(count as f64 / x.len().max(1) as f64, 6))
}

/// Carry both run lengths and the distance since the last counted sample across blocks.
///
/// # Errors
/// Rejects a carried state whose counters would overflow in this block.
pub fn clipping_block(
    x: &[f64],
    rate: f64,
    rails: [f64; 2],
    state: [usize; 4],
) -> Result<[usize; 4], InvalidArgument> {
    let [mut count, mut gap, low, high] = state;
    // The first run can count a pending gap. Later runs count only new samples.
    if count
        .checked_add(gap)
        .and_then(|n| n.checked_add(x.len()))
        .is_none()
        || low.max(high).checked_add(x.len()).is_none()
    {
        return Err(InvalidArgument("invalid rail state"));
    }
    let minimum = (rate * 40. / 1e6).ceil().max(2.) as usize;
    let mut runs = [low, high];
    for &v in x {
        gap += 1;
        for (run, rail) in runs.iter_mut().zip(rails) {
            if rail == 0. || (v - rail).abs() > 1e-8 + 1e-5 * rail.abs() {
                *run = 0;
                continue;
            }
            *run += 1;
            if *run >= minimum {
                count += gap.min(*run);
                gap = 0;
            }
        }
    }
    Ok([count, gap, runs[0], runs[1]])
}

/// SNR, noise floor and voiced level IQR. Unmeasurable fields are NaN.
///
/// # Errors
/// Requires sorted finite frame times. Propagates percentile errors.
pub fn estimate_snr_and_levels(x: &[f64], times: &[f64], rate: f64) -> Output {
    validate_times(times)?;
    let mut out = [f64::NAN; 3];
    let width = (0.025 * rate) as usize;
    let hop = (0.0125 * rate) as usize;
    if width < 2 || hop == 0 || x.len() / 2 < width {
        return Ok(out.to_vec());
    }
    let (mut voiced, mut noise) = (Vec::new(), Vec::new());
    let mut squares = vec![0.; width];
    for (i, frame) in x.windows(width).step_by(hop).enumerate() {
        let t = ((i * hop) as f64 + width as f64 / 2.) / rate;
        for (s, &v) in squares.iter_mut().zip(frame) {
            *s = v * v
        }
        let pool = if near(times, t, 0.02 + 1e-9) {
            &mut voiced
        } else {
            &mut noise
        };
        pool.push(mean(&squares));
    }
    let db = |e: f64| 10. * libm::log10(e);
    let levels: Vec<_> = voiced.iter().filter(|&&v| v > 0.).map(|&v| db(v)).collect();
    if levels.len() >= 10 {
        let [lo, hi] = percentiles(&levels, [25., 75.])?;
        out[2] = one(hi - lo);
    }
    if voiced.len() >= 10 && noise.len() >= 10 && mean(&voiced) > 0. {
        noise.retain(|&e| e > 0.);
        if noise.len() < 10 {
            out[0] = 80.;
        } else {
            let [floor] = percentiles(&noise, [10.])?;
            out[1] = one(db(floor));
            let snr = db(mean(&voiced) / floor);
            if snr.is_finite() {
                out[0] = one(snr.clamp(0., 80.));
            }
        }
    }
    Ok(out.to_vec())
}
