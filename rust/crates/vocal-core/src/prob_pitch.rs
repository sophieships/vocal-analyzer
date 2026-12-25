//! Unified probabilistic pitch tracker (multi-observer NACF + harmonic salience)
//! with exact offline Viterbi decoding and bounded fixed-lag streaming smoothing.
//!
//! Pure scalar `f64` + `libm`, zero `unsafe`, bit-identical across native and WebAssembly.

pub(crate) mod high_pass;
pub(crate) mod viterbi;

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
/// Quiet frames dominated by energy near the pitch floor are rejected below this RMS.
const RUMBLE_RMS: f64 = 0.005;
/// Loudest-frame RMS at which scaling leaves both gates unchanged, about -16 dBFS.
const GATE_REFERENCE_RMS: f64 = 0.158;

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
///
/// # Errors
/// Returns an error for a sample rate below 4 kHz, an invalid pitch range,
/// nonpositive frame timing, or an invalid RMS floor or jump limit.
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
    if !config.max_jump_semitones.is_finite() || config.max_jump_semitones < 0.0 {
        return Err(InvalidArgument(
            "max_jump_semitones must be non-negative and finite",
        ));
    }
    Ok(())
}

/// Mean of one analysis frame and its RMS about that mean, the level both gates compare.
fn frame_level(frame: &[f64]) -> (f64, f64) {
    let dc = mean(frame);
    let sum_sq = frame.iter().fold(0.0, |sum, &sample| {
        let c = sample - dc;
        sum + c * c
    });
    (dc, (sum_sq / (frame.len() as f64)).sqrt())
}

#[derive(Debug, Clone)]
struct PitchBin {
    hz: f64,
    lag: f64,
    oct_from_ref: f64,
}

struct Observation {
    nacf: Vec<f64>,
    mag: Vec<f64>,
    total_power: f64,
}

/// Precomputed grid, window, and window autocorrelation shared by offline and streaming paths.
#[derive(Debug, Clone)]
pub(crate) struct PitchGrid {
    sample_rate_hz: u32,
    config: ProbPitchConfig,
    rumble_rms: f64,
    win_len: usize,
    hop_len: usize,
    fft_size: usize,
    window: Vec<f64>,
    window_autocorr: Vec<f64>,
    bins: Vec<PitchBin>,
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
        let hop = libm::round(config.hop_s * rate);
        if hop > isize::MAX as f64 {
            return Err(InvalidArgument("pitch hop exceeds sample capacity"));
        }
        let hop_len = (hop as usize).max(1);
        let periods = libm::ceil(2.0 * rate / config.pitch_floor_hz);
        if periods > (win_len - 4) as f64 {
            return Err(InvalidArgument(
                "window_s is too short for two periods at pitch_floor_hz",
            ));
        }
        let fft_size = win_len
            .checked_mul(2)
            .and_then(usize::checked_next_power_of_two)
            .filter(|&n| std::alloc::Layout::array::<Complex>(n).is_ok())
            .ok_or(InvalidArgument("pitch window exceeds FFT capacity"))?;
        let window = hanning(win_len);
        let w_spec = fft::rfft(&window, fft_size)?;
        let w_pow: Vec<Complex> = w_spec.iter().map(|&c| c * c.conj()).collect();
        let mut w_ac = fft::irfft(&w_pow, fft_size)?;
        w_ac.truncate(win_len);
        let &zero = w_ac
            .first()
            .ok_or(InvalidArgument("empty window autocorrelation"))?;
        let w0 = if zero > 0.0 { zero } else { 1.0 };
        for value in &mut w_ac {
            *value /= w0;
        }

        let octaves = libm::log2(config.pitch_ceiling_hz / config.pitch_floor_hz);
        let n_bins = (libm::floor(octaves * 12.0 * BINS_PER_SEMITONE) as usize) + 1;
        // Backpointers use state 0 for unvoiced and 1..=n_bins for voiced.
        if n_bins > usize::from(u16::MAX) {
            return Err(InvalidArgument(
                "too many pitch bins for Viterbi backpointers",
            ));
        }
        let mut bins = Vec::with_capacity(n_bins);
        let ref_hz = 150.0;
        for idx in 0..n_bins {
            let oct = (idx as f64) * SEMITONE_STEP / 12.0;
            let f = config.pitch_floor_hz * libm::exp2(oct);
            bins.push(PitchBin {
                hz: f,
                lag: rate / f,
                oct_from_ref: libm::log2(f / ref_hz),
            });
        }

        // The most distant pair of voiced states is n_bins - 1 steps apart.
        let max_step_bins = (libm::floor(config.max_jump_semitones * BINS_PER_SEMITONE) as usize)
            .max(1)
            .min(n_bins - 1);
        let mut jump_costs = Vec::with_capacity(2 * max_step_bins + 1);
        for i in 0..=2 * max_step_bins {
            let st = (i.abs_diff(max_step_bins) as f64) * SEMITONE_STEP;
            jump_costs.push(config.jump_weight_per_st2 * st * st);
        }

        Ok(Self {
            sample_rate_hz,
            config,
            rumble_rms: RUMBLE_RMS,
            win_len,
            hop_len,
            fft_size,
            window,
            window_autocorr: w_ac,
            bins,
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

    /// Set the level gates relative to the loudest frame, so recording gain cannot change
    /// which frames are voiced. The loudest frame, unlike the sample peak, is measured as the
    /// gates are, and one click barely moves it. A recording that never rises above the silence
    /// gate keeps the fixed gates, so silence stays unvoiced.
    fn scale_gates_to<'a>(&mut self, frames: impl Iterator<Item = &'a [f64]>) {
        let loudest = frames.map(|f| frame_level(f).1).fold(0.0, f64::max);
        if loudest > self.config.min_rms {
            let scale = loudest / GATE_REFERENCE_RMS;
            self.config.min_rms *= scale;
            self.rumble_rms *= scale;
        }
    }

    /// Compute window-corrected NACF, spectral magnitudes, and total spectral power for one frame.
    /// Returns `None` for silent/degenerate frames.
    fn frame_nacf_and_mag(&self, frame: &[f64]) -> Result<Option<Observation>, InvalidArgument> {
        if frame.len() != self.win_len {
            return Err(InvalidArgument("pitch frame length differs from window"));
        }
        let (dc, rms) = frame_level(frame);
        if !rms.is_finite() || rms <= self.config.min_rms {
            return Ok(None);
        }

        let windowed: Vec<f64> = frame
            .iter()
            .zip(&self.window)
            .map(|(&sample, &w)| (sample - dc) * w)
            .collect();
        let spectrum = fft::rfft(&windowed, self.fft_size)?;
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
            return Ok(None);
        }

        let bins_per_hz = self.fft_size as f64 / f64::from(self.sample_rate_hz);
        // Removing rumble exposes quiet residue close to the default pitch floor.
        let low_bins = (80.0 * bins_per_hz) as usize;
        if rms < self.rumble_rms
            && power.iter().take(low_bins).map(|p| p.re).sum::<f64>() > 0.5 * total_power
        {
            return Ok(None);
        }

        // Broadband noise and voiced frication dilute periodicity. Apply a second-order
        // Butterworth power response to the NACF only, retaining full harmonic evidence.
        let start = ((4000.0 * bins_per_hz) as usize).min(n_spec);
        let end = ((7500.0 * bins_per_hz) as usize).min(n_spec);
        let band = mag
            .get(start..end)
            .ok_or(InvalidArgument("invalid pitch spectrum band"))?;
        let sum = band.iter().sum::<f64>();
        let band_power = power
            .get(start..end)
            .ok_or(InvalidArgument("invalid pitch power band"))?
            .iter()
            .map(|p| p.re)
            .sum::<f64>();
        let diffuse = sum * sum;
        // Require low-frequency voice energy so an isolated high tone in noise
        // cannot start a new pitch contour solely because of the low-pass.
        let voice_bins = (350.0 * bins_per_hz) as usize;
        let voice = power.iter().take(voice_bins).map(|p| p.re).sum::<f64>();
        if voice > 0.04 * total_power
            && diffuse > 0.08 * band.len() as f64 * total_power
            && diffuse > 0.70 * band.len() as f64 * band_power
        {
            let cutoff = 2500.0 * bins_per_hz;
            for (i, p) in power.iter_mut().enumerate() {
                let ratio = i as f64 / cutoff;
                let squared = ratio * ratio;
                p.re /= 1.0 + squared * squared;
            }
        }

        let ac = fft::irfft(&power, self.fft_size)?;
        let ac = ac
            .get(..self.win_len)
            .ok_or(InvalidArgument("short pitch autocorrelation"))?;
        let &ac0 = ac
            .first()
            .ok_or(InvalidArgument("empty pitch autocorrelation"))?;
        if ac0 <= 0.0 || !ac0.is_finite() {
            return Ok(None);
        }
        // Keep only the window lags in the smoother, without the FFT padding.
        let mut nacf = Vec::with_capacity(self.win_len);
        nacf.push(1.0);
        for (&value, &rw) in ac.iter().zip(&self.window_autocorr).skip(1) {
            nacf.push(if rw >= MIN_WINDOW_AUTOCORR {
                ((value / ac0) / rw).clamp(-1.0, 1.0)
            } else {
                0.0
            });
        }
        Ok(Some(Observation {
            nacf,
            mag,
            total_power,
        }))
    }

    /// Compute state emission log-scores (state 0 = unvoiced, 1..=N = voiced bins)
    /// and the frame's normalized autocorrelation vector (for parabolic F0 refinement).
    fn observe_frame(&self, frame: &[f64]) -> Result<(Vec<f64>, Vec<f64>), InvalidArgument> {
        let mut emissions = Vec::with_capacity(self.bins.len() + 1);
        let Some(Observation {
            nacf,
            mag,
            total_power,
        }) = self.frame_nacf_and_mag(frame)?
        else {
            emissions.push(self.config.voicing_threshold + 1.0);
            emissions.resize(self.bins.len() + 1, -1.0);
            return Ok((emissions, vec![0.0; self.win_len]));
        };
        let n_spec = mag.len();
        // The positive lobe around zero lag is self-similarity within a cycle.
        // On slow drift it can outscore every period and pin F0 to the ceiling.
        let first_crossing = nacf.iter().position(|&v| v <= 0.0).unwrap_or(self.win_len);

        // Normalize spectral magnitudes by RMS spectral amplitude so salience is level-invariant.
        let spec_rms = (total_power / (n_spec as f64)).sqrt();
        let inv_spec_rms = if spec_rms > 0.0 { 1.0 / spec_rms } else { 0.0 };
        let rate = f64::from(self.sample_rate_hz);
        let bin_per_hz = (self.fft_size as f64) / rate;
        let nyquist = 0.5 * rate;

        emissions.push(self.config.voicing_threshold);
        for bin in &self.bins {
            let lag = bin.lag;
            let lag_lo = libm::floor(lag) as usize;
            let frac = lag - (lag_lo as f64);
            let nacf_val = if lag_lo >= first_crossing
                && let Some(&[left, right]) =
                    nacf.get(lag_lo..).and_then(|tail| tail.first_chunk::<2>())
            {
                let interp = left * (1.0 - frac) + right * frac;
                interp.clamp(0.0, 1.0)
            } else {
                0.0
            };

            let f0 = bin.hz;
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
                for &m in mag
                    .get(lo..=hi)
                    .ok_or(InvalidArgument("harmonic is outside the pitch spectrum"))?
                {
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

            emissions.push(
                nacf_val * (self.config.nacf_weight + self.config.salience_weight * sal)
                    + self.config.octave_cost_per_oct * bin.oct_from_ref
                    - subharm_pen,
            );
        }

        Ok((emissions, nacf))
    }
}

/// Offline exact Viterbi pitch tracking over a full mono recording.
///
/// `min_rms` applies to a recording whose loudest frame is near -16 dBFS RMS and scales with
/// that frame. Streaming cannot know the loudest frame in advance and keeps fixed gates.
///
/// # Errors
/// Rejects non-finite samples, invalid tracker settings and windows that
/// cannot hold two pitch-floor periods plus four samples or fit the FFT.
pub fn track_pitch_viterbi(
    mut samples: Vec<f64>,
    sample_rate_hz: u32,
    config: &ProbPitchConfig,
) -> Result<Vec<ProbPitchFrame>, InvalidArgument> {
    if !samples.iter().all(|s| s.is_finite()) {
        return Err(InvalidArgument("samples must be finite"));
    }
    let mut grid = PitchGrid::new(sample_rate_hz, *config)?;
    if samples.len() < grid.win_len {
        return Ok(Vec::new());
    }
    let mut hp = high_pass::HighPass::new(sample_rate_hz);
    for sample in &mut samples {
        *sample = hp.filter(*sample);
    }
    let (win_len, hop_len) = (grid.win_len, grid.hop_len);
    let windows = || samples.windows(win_len).step_by(hop_len);
    grid.scale_gates_to(windows());
    let n_frames = windows().len();
    let rate = f64::from(sample_rate_hz);
    let mut backpointers: Vec<Vec<u16>> = Vec::with_capacity(n_frames);
    let mut path = viterbi::Viterbi::default();
    for frame in windows() {
        let (back, _) = path.advance(&grid, frame)?;
        backpointers.push(back);
    }
    let states: Vec<_> = path
        .trace(backpointers.iter().rev().map(Vec::as_slice))
        .collect();

    // Recompute local NACF on demand for voiced frames only so offline Viterbi
    // avoids retaining O(n_frames * win_len) f64 autocorrelation arrays.
    let mut out = Vec::with_capacity(n_frames);
    for (t, (state, frame)) in states.into_iter().rev().zip(windows()).enumerate() {
        let start = t * grid.hop_len;
        let time_s = ((start as f64) + 0.5 * (grid.win_len as f64)) / rate;
        let nacf = if state == 0 {
            Vec::new()
        } else {
            grid.frame_nacf_and_mag(frame)?
                .map_or_else(|| vec![0.0; grid.win_len], |obs| obs.nacf)
        };
        out.push(grid.decode_state(time_s, state, &nacf));
    }
    Ok(out)
}

#[cfg(test)]
mod tests;
