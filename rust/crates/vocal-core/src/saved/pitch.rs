use super::*;
use crate::rolling_stats::std_dev_semitones;

/// PitchResult fields followed by voiced (frame index, time, F0) triples.
pub fn summarize_pitch_frame_track(hz: &[f64], times: &[f64]) -> Output {
    if times.len() != hz.len() {
        return Err(InvalidArgument("pitch arrays must have equal lengths"));
    }
    let voiced: Vec<_> = hz.iter().copied().filter(|&v| v > 0.).collect();
    let mut out = vec![f64::NAN; 14];
    if voiced.is_empty() {
        out[..7].fill(0.);
        return Ok(out);
    }
    let p = percentile(&voiced, &[0., 5., 25., 75., 95., 100.])?;
    let avg = mean(&voiced);
    let sd = std(&voiced);
    out[..6].copy_from_slice(&[avg, median(&voiced), p[0], p[5], sd, p[4] - p[1]].map(one));
    out[6] = round(voiced.len() as f64 / hz.len() as f64, 3);
    out[7] = round(std_dev_semitones(&voiced), 2);
    out[8..13].copy_from_slice(&[p[1], p[2], p[3], p[4], p[3] - p[2]].map(one));
    out[13] = round(sd / avg, 3);
    for (i, &v) in hz.iter().enumerate().filter(|(_, v)| **v > 0.) {
        out.extend([i as f64, times[i], v]);
    }
    Ok(out)
}
