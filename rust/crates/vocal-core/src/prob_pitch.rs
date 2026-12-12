//! Unified probabilistic pitch tracker (multi-observer NACF + harmonic salience)
//! with exact offline Viterbi decoding and bounded fixed-lag streaming smoothing.
//!
//! Pure scalar `f64` + `libm`, zero `unsafe`, bit-identical across native and WebAssembly.

use crate::InvalidArgument;
use crate::fft::{self, Complex};
use crate::numeric::{hanning, mean};

pub const DEFAULT_PROB_PITCH_FLOOR_HZ: f64 = 60.0;
pub const DEFAULT_PROB_PITCH_CEILING_HZ: f64 = 700.0;
pub const DEFAULT_PROB_PITCH_HOP_S: f64 = 0.010;
pub const DEFAULT_PROB_PITCH_WINDOW_S: f64 = 0.050;
pub const DEFAULT_PROB_PITCH_LAG_FRAMES: usize = 10;

const BINS_PER_SEMITONE: f64 = 4.0;
const SEMITONE_STEP: f64 = 1.0 / BINS_PER_SEMITONE;
const MAX_HARMONICS: usize = 8;
const HARMONIC_DECAY: f64 = 0.85;
const MIN_WINDOW_AUTOCORR: f64 = 0.15;

/// Configuration for the probabilistic pitch tracker.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ProbPitchConfig {
    pub pitch_floor_hz: f64,
    pub pitch_ceiling_hz: f64,
    pub hop_s: f64,
    pub window_s: f64,
    pub min_rms: f64,
    pub voicing_threshold: f64,
    pub voicing_switch_cost: f64,
    pub jump_weight_per_st2: f64,
    pub max_jump_semitones: f64,
    pub far_jump_penalty: f64,
    pub octave_cost_per_oct: f64,
    pub nacf_weight: f64,
    pub salience_weight: f64,
    pub odd_harmonic_floor: f64,
    pub subharmonic_penalty: f64,
}

impl Default for ProbPitchConfig {
    fn default() -> Self {
        Self {
            pitch_floor_hz: DEFAULT_PROB_PITCH_FLOOR_HZ,
            pitch_ceiling_hz: DEFAULT_PROB_PITCH_CEILING_HZ,
            hop_s: DEFAULT_PROB_PITCH_HOP_S,
            window_s: DEFAULT_PROB_PITCH_WINDOW_S,
            min_rms: 1e-4,
            voicing_threshold: 0.50,
            voicing_switch_cost: 0.35,
            jump_weight_per_st2: 0.06,
            max_jump_semitones: 6.0,
            far_jump_penalty: 3.0,
            octave_cost_per_oct: 0.020,
            nacf_weight: 0.78,
            salience_weight: 0.22,
            odd_harmonic_floor: 0.15,
            subharmonic_penalty: 0.40,
        }
    }
}

/// One decoded pitch frame.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ProbPitchFrame {
    pub time_s: f64,
    pub f0_hz: Option<f64>,
    pub voiced: bool,
    pub confidence: f64,
}

/// Validate sample rate and configuration bounds.
pub fn validate_config(
    sample_rate_hz: u32,
    config: &ProbPitchConfig,
) -> Result<(), InvalidArgument> {
    if sample_rate_hz < 4000 {
        return Err(InvalidArgument("sample_rate_hz must be at least 4000"));
    }
    if !config.pitch_floor_hz.is_finite()
        || !config.pitch_ceiling_hz.is_finite()
        || config.pitch_floor_hz <= 0.0
        || config.pitch_floor_hz >= config.pitch_ceiling_hz
    {
        return Err(InvalidArgument("pitch bounds must be positive and ordered"));
    }
    if config.pitch_ceiling_hz >= 0.45 * f64::from(sample_rate_hz) {
        return Err(InvalidArgument(
            "pitch_ceiling_hz must be below 0.45 * sample_rate_hz",
        ));
    }
    if !config.hop_s.is_finite()
        || !config.window_s.is_finite()
        || config.hop_s <= 0.0
        || config.window_s <= 0.0
    {
        return Err(InvalidArgument("hop_s and window_s must be positive"));
    }
    if !config.min_rms.is_finite() || config.min_rms < 0.0 {
        return Err(InvalidArgument("min_rms must be non-negative and finite"));
    }
    Ok(())
}

/// Precomputed grid, window, and window autocorrelation shared by offline and streaming paths.
#[derive(Debug, Clone)]
pub(crate) struct PitchGrid {
    sample_rate_hz: u32,
    config: ProbPitchConfig,
    win_len: usize,
    hop_len: usize,
    fft_size: usize,
    window: Vec<f64>,
    window_autocorr: Vec<f64>,
    freqs_hz: Vec<f64>,
    lags: Vec<f64>,
    oct_from_ref: Vec<f64>,
    max_step_bins: usize,
    jump_costs: Vec<f64>,
}

impl PitchGrid {
    pub(crate) fn new(
        sample_rate_hz: u32,
        config: ProbPitchConfig,
    ) -> Result<Self, InvalidArgument> {
        validate_config(sample_rate_hz, &config)?;
        let rate = f64::from(sample_rate_hz);
        let win_len = (libm::round(config.window_s * rate) as usize).max(16);
        let hop_len = (libm::round(config.hop_s * rate) as usize).max(1);
        let min_needed = (libm::ceil(2.0 * rate / config.pitch_floor_hz) as usize) + 4;
        if win_len < min_needed {
            return Err(InvalidArgument(
                "window_s is too short for two periods at pitch_floor_hz",
            ));
        }
        let bits = usize::BITS - (2 * win_len - 1).leading_zeros();
        let fft_size = 1usize << bits;
        let window = hanning(win_len);
        let w_spec = fft::rfft(&window, fft_size).expect("positive FFT size");
        let w_pow: Vec<Complex> = w_spec.iter().map(|&c| c * c.conj()).collect();
        let mut w_ac = fft::irfft(&w_pow, fft_size).expect("positive FFT size");
        w_ac.truncate(win_len);
        let w0 = if w_ac[0] > 0.0 { w_ac[0] } else { 1.0 };
        for value in &mut w_ac {
            *value /= w0;
        }

        let octaves = libm::log2(config.pitch_ceiling_hz / config.pitch_floor_hz);
        let n_bins = (libm::floor(octaves * 12.0 * BINS_PER_SEMITONE) as usize) + 1;
        let mut freqs_hz = Vec::with_capacity(n_bins);
        let mut lags = Vec::with_capacity(n_bins);
        let mut oct_from_ref = Vec::with_capacity(n_bins);
        let ref_hz = 150.0;
        for idx in 0..n_bins {
            let oct = (idx as f64) * SEMITONE_STEP / 12.0;
            let f = config.pitch_floor_hz * libm::exp2(oct);
            freqs_hz.push(f);
            lags.push(rate / f);
            oct_from_ref.push(libm::log2(f / ref_hz));
        }

        let max_step_bins =
            (libm::floor(config.max_jump_semitones * BINS_PER_SEMITONE) as usize).max(1);
        let mut jump_costs = Vec::with_capacity(max_step_bins + 1);
        for d in 0..=max_step_bins {
            let st = (d as f64) * SEMITONE_STEP;
            jump_costs.push(config.jump_weight_per_st2 * st * st);
        }

        Ok(Self {
            sample_rate_hz,
            config,
            win_len,
            hop_len,
            fft_size,
            window,
            window_autocorr: w_ac,
            freqs_hz,
            lags,
            oct_from_ref,
            max_step_bins,
            jump_costs,
        })
    }

    pub(crate) fn sample_rate_hz(&self) -> u32 {
        self.sample_rate_hz
    }

    pub(crate) fn win_len(&self) -> usize {
        self.win_len
    }

    pub(crate) fn hop_len(&self) -> usize {
        self.hop_len
    }

    pub(crate) fn n_states(&self) -> usize {
        self.freqs_hz.len() + 1
    }

    /// Compute window-corrected NACF, spectral magnitudes, and total spectral power for one frame.
    /// Returns `None` for silent/degenerate frames.
    fn frame_nacf_and_mag(&self, frame: &[f64]) -> Option<(Vec<f64>, Vec<f64>, f64)> {
        let dc = mean(frame);
        let mut sum_sq = 0.0;
        let mut windowed = Vec::with_capacity(self.win_len);
        for (sample, &w) in frame.iter().zip(&self.window) {
            let c = *sample - dc;
            sum_sq += c * c;
            windowed.push(c * w);
        }
        let rms = (sum_sq / (self.win_len as f64)).sqrt();
        if !rms.is_finite() || rms <= self.config.min_rms {
            return None;
        }

        let spectrum = fft::rfft(&windowed, self.fft_size).expect("positive FFT size");
        let n_spec = spectrum.len();
        let mut power = Vec::with_capacity(n_spec);
        let mut mag = Vec::with_capacity(n_spec);
        let mut total_power = 0.0;
        for c in &spectrum {
            let p = c.re * c.re + c.im * c.im;
            power.push(Complex::new(p, 0.0));
            mag.push(p.sqrt());
            total_power += p;
        }
        if total_power <= 0.0 || !total_power.is_finite() {
            return None;
        }

        let mut ac = fft::irfft(&power, self.fft_size).expect("positive FFT size");
        ac.truncate(self.win_len);
        let ac0 = ac[0];
        if ac0 <= 0.0 || !ac0.is_finite() {
            return None;
        }
        let mut nacf = vec![0.0; self.win_len];
        nacf[0] = 1.0;
        for lag in 1..self.win_len {
            let rw = self.window_autocorr[lag];
            if rw >= MIN_WINDOW_AUTOCORR {
                let raw = (ac[lag] / ac0) / rw;
                nacf[lag] = raw.clamp(-1.0, 1.0);
            }
        }
        Some((nacf, mag, total_power))
    }

    /// Compute state emission log-scores (state 0 = unvoiced, 1..=N = voiced bins)
    /// and the frame's normalized autocorrelation vector (for parabolic F0 refinement).
    pub(crate) fn observe_frame(&self, frame: &[f64]) -> (Vec<f64>, Vec<f64>) {
        let n_voiced = self.freqs_hz.len();
        let mut emissions = vec![0.0; n_voiced + 1];
        let Some((nacf, mag, total_power)) = self.frame_nacf_and_mag(frame) else {
            emissions[0] = self.config.voicing_threshold + 1.0;
            for item in &mut emissions[1..] {
                *item = -1.0;
            }
            return (emissions, vec![0.0; self.win_len]);
        };
        let n_spec = mag.len();

        // Normalize spectral magnitudes by RMS spectral amplitude so salience is level-invariant.
        let spec_rms = (total_power / (n_spec as f64)).sqrt();
        let inv_spec_rms = if spec_rms > 0.0 { 1.0 / spec_rms } else { 0.0 };
        let rate = f64::from(self.sample_rate_hz);
        let bin_per_hz = (self.fft_size as f64) / rate;
        let nyquist = 0.5 * rate;

        emissions[0] = self.config.voicing_threshold;
        for i in 0..n_voiced {
            let lag = self.lags[i];
            let lag_lo = libm::floor(lag) as usize;
            let frac = lag - (lag_lo as f64);
            let nacf_val = if lag_lo + 1 < self.win_len {
                let interp = nacf[lag_lo] * (1.0 - frac) + nacf[lag_lo + 1] * frac;
                interp.clamp(0.0, 1.0)
            } else {
                0.0
            };

            let f0 = self.freqs_hz[i];
            let mut sal_sum = 0.0;
            let mut odd_pow = 0.0;
            let mut even_pow = 0.0;
            let mut weight_sum = 0.0;
            let mut w_h = 1.0;
            for h in 1..=MAX_HARMONICS {
                let fh = (h as f64) * f0;
                if fh >= nyquist * 0.95 {
                    break;
                }
                let center_bin = libm::round(fh * bin_per_hz) as usize;
                let lo = center_bin.saturating_sub(1);
                let hi = (center_bin + 1).min(n_spec - 1);
                let mut peak = 0.0;
                for &m in &mag[lo..=hi] {
                    if m > peak {
                        peak = m;
                    }
                }
                // Compress peak magnitude relative to spectral RMS into [0, 1] for salience,
                // and use log1p(norm_m) for odd/even balance so a single resonant formant on H2
                // (e.g. open /a/ when F1 ~= 2*F0) cannot drown out present odd harmonics while
                // true subharmonic valleys still score near zero.
                let norm_m = peak * inv_spec_rms;
                let contrib = norm_m / (norm_m + 1.5);
                sal_sum += w_h * contrib;
                let log_m = libm::log1p(norm_m);
                if h % 2 == 1 {
                    odd_pow += log_m;
                } else {
                    even_pow += log_m;
                }
                weight_sum += w_h;
                w_h *= HARMONIC_DECAY;
            }
            let sal = if weight_sum > 0.0 {
                sal_sum / weight_sum
            } else {
                0.0
            };
            let total_harm_pow = odd_pow + even_pow;
            let odd_ratio = if total_harm_pow > 1e-18 {
                odd_pow / total_harm_pow
            } else {
                0.0
            };
            let subharm_pen = if odd_ratio < self.config.odd_harmonic_floor {
                self.config.subharmonic_penalty * (1.0 - odd_ratio / self.config.odd_harmonic_floor)
            } else {
                0.0
            };

            emissions[i + 1] = nacf_val
                * (self.config.nacf_weight + self.config.salience_weight * sal)
                + self.config.octave_cost_per_oct * self.oct_from_ref[i]
                - subharm_pen;
        }

        (emissions, nacf)
    }

    /// Refine a winning voiced state index (`1..=N`) via local peak + parabolic interpolation.
    pub(crate) fn decode_state(&self, time_s: f64, state: usize, nacf: &[f64]) -> ProbPitchFrame {
        if state == 0 {
            return ProbPitchFrame {
                time_s,
                f0_hz: None,
                voiced: false,
                confidence: 0.0,
            };
        }
        let bin = state - 1;
        let nominal_lag = self.lags[bin];
        let center = (libm::round(nominal_lag) as usize).clamp(1, self.win_len - 2);
        let lo = center.saturating_sub(2).max(1);
        let hi = (center + 2).min(self.win_len - 2);
        let mut best_lag = center;
        for lag in lo..=hi {
            if nacf[lag] > nacf[best_lag] {
                best_lag = lag;
            }
        }
        let before = nacf[best_lag - 1];
        let at = nacf[best_lag];
        let after = nacf[best_lag + 1];
        let denom = before - 2.0 * at + after;
        let offset = if denom.abs() > 1e-12 && at >= before && at >= after {
            (0.5 * (before - after) / denom).clamp(-0.5, 0.5)
        } else {
            0.0
        };
        let refined_lag = (best_lag as f64) + offset;
        let f0 = (f64::from(self.sample_rate_hz) / refined_lag)
            .clamp(self.config.pitch_floor_hz, self.config.pitch_ceiling_hz);
        ProbPitchFrame {
            time_s,
            f0_hz: Some(f0),
            voiced: true,
            confidence: at.clamp(0.0, 1.0),
        }
    }

    /// One Viterbi DP step: returns `(next_scores, backpointers)`.
    pub(crate) fn viterbi_step(&self, prev: &[f64], emissions: &[f64]) -> (Vec<f64>, Vec<u16>) {
        let n_states = self.n_states();
        let n_voiced = n_states - 1;
        let mut next = vec![f64::NEG_INFINITY; n_states];
        let mut back = vec![0u16; n_states];

        // Find best previous voiced state once for unvoiced transition and far-jump fallback.
        let mut best_v_idx = 1usize;
        let mut best_v_score = prev[1];
        for (s, &val) in prev.iter().enumerate().take(n_states).skip(2) {
            if val > best_v_score {
                best_v_score = val;
                best_v_idx = s;
            }
        }

        // State 0 (unvoiced): from U (0 cost) or best V (-switch_cost).
        let u_from_u = prev[0];
        let u_from_v = best_v_score - self.config.voicing_switch_cost;
        if u_from_v > u_from_u {
            next[0] = u_from_v + emissions[0];
            back[0] = best_v_idx as u16;
        } else {
            next[0] = u_from_u + emissions[0];
            back[0] = 0;
        }

        // Voiced states 1..=n_voiced.
        let from_u_base = prev[0] - self.config.voicing_switch_cost;
        let far_base = best_v_score - self.config.far_jump_penalty;
        for j in 0..n_voiced {
            let mut best_score = from_u_base;
            let mut best_prev = 0u16;
            if far_base > best_score {
                best_score = far_base;
                best_prev = best_v_idx as u16;
            }
            let lo = j.saturating_sub(self.max_step_bins);
            let hi = (j + self.max_step_bins).min(n_voiced - 1);
            for (i, &prev_val) in prev[1..].iter().enumerate().take(hi + 1).skip(lo) {
                let d = i.abs_diff(j);
                let cand = prev_val - self.jump_costs[d];
                if cand > best_score {
                    best_score = cand;
                    best_prev = (i + 1) as u16;
                }
            }
            next[j + 1] = best_score + emissions[j + 1];
            back[j + 1] = best_prev;
        }

        // Subtract max score to keep running DP values bounded over hours-long streams.
        let mut max_score = next[0];
        for &v in &next[1..] {
            if v > max_score {
                max_score = v;
            }
        }
        if max_score.is_finite() {
            for v in &mut next {
                *v -= max_score;
            }
        }

        (next, back)
    }
}

/// Offline exact Viterbi pitch tracking over a full mono recording.
pub fn track_pitch_viterbi(
    samples: &[f64],
    sample_rate_hz: u32,
    config: &ProbPitchConfig,
) -> Result<Vec<ProbPitchFrame>, InvalidArgument> {
    if !samples.iter().all(|s| s.is_finite()) {
        return Err(InvalidArgument("samples must be finite"));
    }
    let grid = PitchGrid::new(sample_rate_hz, *config)?;
    if samples.len() < grid.win_len {
        return Ok(Vec::new());
    }
    let n_frames = (samples.len() - grid.win_len) / grid.hop_len + 1;
    let rate = f64::from(sample_rate_hz);
    let mut backpointers: Vec<Vec<u16>> = Vec::with_capacity(n_frames);
    let mut dp = Vec::new();

    for f_idx in 0..n_frames {
        let start = f_idx * grid.hop_len;
        let frame = &samples[start..start + grid.win_len];
        let (emissions, _) = grid.observe_frame(frame);
        if f_idx == 0 {
            dp = emissions;
            backpointers.push(vec![0u16; grid.n_states()]);
        } else {
            let (next, back) = grid.viterbi_step(&dp, &emissions);
            dp = next;
            backpointers.push(back);
        }
    }

    let mut best_last = 0usize;
    for (s, &val) in dp.iter().enumerate().skip(1) {
        if val > dp[best_last] {
            best_last = s;
        }
    }
    let mut states = vec![0usize; n_frames];
    states[n_frames - 1] = best_last;
    for t in (1..n_frames).rev() {
        states[t - 1] = backpointers[t][states[t]] as usize;
    }

    // Recompute local NACF on demand for voiced frames only so offline Viterbi
    // avoids retaining O(n_frames * win_len) f64 autocorrelation arrays.
    let mut out = Vec::with_capacity(n_frames);
    for (t, &state) in states.iter().enumerate() {
        let start = t * grid.hop_len;
        let time_s = ((start as f64) + 0.5 * (grid.win_len as f64)) / rate;
        if state == 0 {
            out.push(ProbPitchFrame {
                time_s,
                f0_hz: None,
                voiced: false,
                confidence: 0.0,
            });
        } else {
            let frame = &samples[start..start + grid.win_len];
            let nacf = grid
                .frame_nacf_and_mag(frame)
                .map_or_else(|| vec![0.0; grid.win_len], |(n, _, _)| n);
            out.push(grid.decode_state(time_s, state, &nacf));
        }
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sine_wave(freq_hz: f64, rate: u32, duration_s: f64) -> Vec<f64> {
        let n = (f64::from(rate) * duration_s) as usize;
        (0..n)
            .map(|i| {
                let t = (i as f64) / f64::from(rate);
                0.5 * libm::sin(2.0 * core::f64::consts::PI * freq_hz * t)
            })
            .collect()
    }

    #[test]
    fn tracks_high_pitch_without_octave_drop() {
        let audio = sine_wave(440.0, 16000, 0.3);
        let frames = track_pitch_viterbi(&audio, 16000, &ProbPitchConfig::default()).unwrap();
        assert!(!frames.is_empty());
        for frame in &frames {
            let f0 = frame.f0_hz.expect("voiced");
            assert!((f0 - 440.0).abs() < 2.0, "got {f0}");
        }
    }
}
