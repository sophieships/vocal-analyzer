use super::*;

/// Keep the union of both rails, including the case where their tolerances overlap.
pub fn estimate_clipping_fraction(x: &[f64], rate: f64) -> f64 {
    let rails = [
        x.iter().copied().fold(f64::INFINITY, f64::min),
        x.iter().copied().fold(f64::NEG_INFINITY, f64::max),
    ];
    let minimum = (rate * 40. / 1e6).ceil().max(2.) as usize;
    let mut runs = [0; 2];
    let mut end = 0;
    let mut count = 0;
    for (i, &v) in x.iter().enumerate() {
        for (run, rail) in runs.iter_mut().zip(rails) {
            if rail == 0. || (v - rail).abs() > 1e-8 + 1e-5 * rail.abs() {
                *run = 0;
                continue;
            }
            *run += 1;
            if *run >= minimum {
                count += (i + 1 - end).min(*run);
                end = i + 1;
            }
        }
    }
    round(count as f64 / x.len().max(1) as f64, 6)
}

/// SNR, noise floor and voiced level IQR. Unmeasurable fields are NaN.
pub fn estimate_snr_and_levels(x: &[f64], times: &[f64], rate: f64) -> Output {
    let mut out = vec![f64::NAN; 3];
    let width = (0.025 * rate) as usize;
    let hop = (0.0125 * rate) as usize;
    if width < 2 || hop == 0 || x.len() / 2 < width {
        return Ok(out);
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
        let q = percentile(&levels, &[25., 75.])?;
        out[2] = one(q[1] - q[0]);
    }
    if voiced.len() >= 10 && noise.len() >= 10 && mean(&voiced) > 0. {
        noise.retain(|&e| e > 0.);
        if noise.len() < 10 {
            out[0] = 80.;
        } else {
            let floor = percentile(&noise, &[10.])?[0];
            out[1] = one(db(floor));
            let snr = db(mean(&voiced) / floor);
            if snr.is_finite() {
                out[0] = one(snr.clamp(0., 80.));
            }
        }
    }
    Ok(out)
}
