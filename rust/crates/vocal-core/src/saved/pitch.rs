use super::*;
use crate::rolling_stats::std_dev_semitones;

/// PitchResult fields followed by voiced (frame index, time, F0) triples.
///
/// # Errors
/// Requires aligned frequencies and sorted finite times. Propagates percentile errors.
pub fn summarize_pitch_frame_track(hz: &[f64], times: &[f64]) -> Output {
    if times.len() != hz.len() {
        return Err(InvalidArgument("pitch arrays must have equal lengths"));
    }
    validate_times(times)?;
    let voiced: Vec<_> = hz.iter().copied().filter(|&v| v > 0.).collect();
    let mut out = Vec::with_capacity(14 + 3 * voiced.len());
    if voiced.is_empty() {
        out.extend([0.; 7]);
        out.extend([f64::NAN; 7]);
        return Ok(out);
    }
    let [min, p5, p25, p75, p95, max] = percentiles(&voiced, [0., 5., 25., 75., 95., 100.])?;
    let avg = mean(&voiced);
    let sd = std(&voiced);
    out.extend([avg, median(&voiced), min, max, sd, p95 - p5].map(one));
    out.push(round(voiced.len() as f64 / hz.len() as f64, 3));
    out.push(round(std_dev_semitones(&voiced), 2));
    out.extend([p5, p25, p75, p95, p75 - p25].map(one));
    out.push(round(sd / avg, 3));
    for (i, (&v, &t)) in hz.iter().zip(times).enumerate() {
        if v > 0. {
            out.extend([i as f64, t, v]);
        }
    }
    Ok(out)
}
