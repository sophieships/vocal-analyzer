//! Streaming harmonic-envelope resonance scale accumulator for live sessions.
//!
//! Runs at 10 ms harmonic frames (2 frames per 20 ms packet) on the 16 kHz decimated stream
//! with exponential decay over voiced time, matching the Phase 0 validated configuration
//! (half-life 2.5 s voiced, template variety >= 6.5, curve margin >= 0.30, silence expiry).

use crate::InvalidArgument;
use crate::resampling::{DEFAULT_NUM_TAPS, RESONANCE_ANALYSIS_RATE_HZ, StreamingDecimator};
use crate::resonance_scale::{
    HOP_S, MAX_SHIFT, NUM_SHIFTS, SAMPLE_RATE_HZ, TEMPLATE_COUNT, argmin, curve_shape,
    decode_packaged_templates, du, estimate_shift, extract_harmonic_frame, scale_of,
    single_frame_costs,
};
use crate::ring_buffer::{FrameScheduler, MonoRingBuffer};
use crate::rounding::python_round;

/// Maximum analysis half-window at 16 kHz (25 ms = 400 samples, full window = 50 ms).
const ANALYSIS_WINDOW_S: f64 = 0.050;
const HALF_WINDOW_SAMPLES: usize = 400;
const FULL_WINDOW_SAMPLES: usize = 2 * HALF_WINDOW_SAMPLES;
const BUFFER_DURATION_S: f64 = 0.250;
/// Chunk cap per ring append so oversized packets drain every 10 ms frame before eviction.
const MAX_CHUNK_SAMPLES: usize = 1_600;

/// Jackknife block configuration: up to 16 completed 50-frame blocks (0.5 s each = 8.0 s,
/// covering ~89% of the 2.5 s half-life tail) plus 1 active block.
const MAX_JACKKNIFE_BLOCKS: usize = 17;
const BLOCK_FRAMES: usize = 50;
const MIN_JACKKNIFE_BLOCKS: usize = 3;

/// Settings for [`StreamingResonanceScaleAccumulator`].
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ResonanceScaleConfig {
    pub half_life_voiced_s: f64,
    pub min_voiced_frames: u64,
    pub steady_voiced_frames: u64,
    pub min_template_variety: f64,
    pub min_margin: f64,
    pub silence_reset_s: f64,
}

impl Default for ResonanceScaleConfig {
    fn default() -> Self {
        Self {
            half_life_voiced_s: 2.5,
            min_voiced_frames: 150,
            steady_voiced_frames: 300,
            min_template_variety: 6.5,
            min_margin: 0.30,
            silence_reset_s: 10.0,
        }
    }
}

/// Wire-ready live resonance scale estimate (`RealtimeResonanceScaleEstimate`).
#[derive(Debug, Clone, PartialEq)]
pub struct RealtimeResonanceScaleEstimate {
    pub confidence: &'static str,
    pub reasons: Vec<&'static str>,
    pub scale: Option<f64>,
    pub uncertainty_pct: Option<f64>,
    pub voiced_s: f64,
    pub template_variety: Option<f64>,
    pub margin: Option<f64>,
    pub fit_rms_db: Option<f64>,
}

impl RealtimeResonanceScaleEstimate {
    pub fn unavailable(reason: &'static str, voiced_s: f64) -> Self {
        Self {
            confidence: "unavailable",
            reasons: vec![reason],
            scale: None,
            uncertainty_pct: None,
            voiced_s: python_round(voiced_s, 2),
            template_variety: None,
            margin: None,
            fit_rms_db: None,
        }
    }
}

/// Exponentially decayed streaming accumulator for live `resonance_scale`.
#[derive(Debug)]
pub struct StreamingResonanceScaleAccumulator {
    sample_rate_hz: u32,
    config: ResonanceScaleConfig,
    decay: f64,
    templates: Vec<f32>,
    buffer: MonoRingBuffer,
    scheduler: FrameScheduler,
    samples_seen: u64,
    weighted_costs: [f64; NUM_SHIFTS],
    weighted_usage: Box<[[f64; TEMPLATE_COUNT]; NUM_SHIFTS]>,
    weight_sum: f64,
    voiced_frames: u64,
    silence_s: f64,
    blocks: Box<[[f64; NUM_SHIFTS]; MAX_JACKKNIFE_BLOCKS]>,
    block_count: usize,
    block_cursor: usize,
    cur_block_frames: usize,
}

impl StreamingResonanceScaleAccumulator {
    /// # Errors
    /// Rejects unsupported rates, invalid tuning limits or invalid packaged templates.
    pub fn new(sample_rate_hz: u32, config: ResonanceScaleConfig) -> Result<Self, InvalidArgument> {
        if sample_rate_hz < SAMPLE_RATE_HZ {
            return Err(InvalidArgument(
                "resonance_scale requires sample_rate_hz >= 16000",
            ));
        }
        if !config.half_life_voiced_s.is_finite() || config.half_life_voiced_s <= 0.0 {
            return Err(InvalidArgument(
                "half_life_voiced_s must be finite and positive",
            ));
        }
        if config.min_voiced_frames == 0 || config.steady_voiced_frames < config.min_voiced_frames {
            return Err(InvalidArgument(
                "steady_voiced_frames must be >= min_voiced_frames > 0",
            ));
        }
        if !config.min_template_variety.is_finite() || config.min_template_variety < 1.0 {
            return Err(InvalidArgument(
                "min_template_variety must be finite and >= 1.0",
            ));
        }
        if !config.min_margin.is_finite() || !(0.0..=1.0).contains(&config.min_margin) {
            return Err(InvalidArgument("min_margin must be between 0.0 and 1.0"));
        }
        if !config.silence_reset_s.is_finite() || config.silence_reset_s <= 0.0 {
            return Err(InvalidArgument(
                "silence_reset_s must be finite and positive",
            ));
        }
        let half_life_frames = config.half_life_voiced_s / HOP_S;
        let decay = libm::pow(0.5, 1.0 / half_life_frames);
        Ok(Self {
            sample_rate_hz,
            config,
            decay,
            templates: decode_packaged_templates()?,
            buffer: MonoRingBuffer::new(sample_rate_hz, BUFFER_DURATION_S)?,
            scheduler: FrameScheduler::new(sample_rate_hz, HOP_S)?,
            samples_seen: 0,
            weighted_costs: [0.0; NUM_SHIFTS],
            weighted_usage: Box::new([[0.0; TEMPLATE_COUNT]; NUM_SHIFTS]),
            weight_sum: 0.0,
            voiced_frames: 0,
            silence_s: 0.0,
            blocks: Box::new([[0.0; NUM_SHIFTS]; MAX_JACKKNIFE_BLOCKS]),
            block_count: 0,
            block_cursor: 0,
            cur_block_frames: 0,
        })
    }

    /// Clear accumulated cost history (called automatically after prolonged silence).
    pub fn reset_accumulated(&mut self) {
        self.weighted_costs = [0.0; NUM_SHIFTS];
        for row in self.weighted_usage.iter_mut() {
            *row = [0.0; TEMPLATE_COUNT];
        }
        self.weight_sum = 0.0;
        self.voiced_frames = 0;
        for blk in self.blocks.iter_mut() {
            *blk = [0.0; NUM_SHIFTS];
        }
        self.block_count = 0;
        self.block_cursor = 0;
        self.cur_block_frames = 0;
    }

    /// Feed decimated 16 kHz samples along with the current packet's voiced `f0_hz` (if any).
    ///
    /// # Errors
    /// Propagates buffer, clock, harmonic fit and accumulation errors.
    pub fn add_samples(
        &mut self,
        samples_16k: &[f32],
        f0_hz: Option<f64>,
        packet_duration_s: f64,
    ) -> Result<(), InvalidArgument> {
        if samples_16k.is_empty() {
            self.record_silence(packet_duration_s);
            return Ok(());
        }
        let valid_f0 = f0_hz.filter(|f| f.is_finite() && *f > 0.0);
        if valid_f0.is_none() {
            self.record_silence(packet_duration_s);
        } else {
            self.silence_s = 0.0;
        }

        let hop = self.scheduler.hop_samples();
        let rate = f64::from(self.sample_rate_hz);
        for chunk in samples_16k.chunks(MAX_CHUNK_SAMPLES) {
            let timestamp_s = self.samples_seen as f64 / rate;
            self.samples_seen += chunk.len() as u64;
            self.buffer.append(chunk, timestamp_s)?;
            let positions = self.scheduler.accept(chunk.len() as u64, timestamp_s)?;
            let Some(f0) = valid_f0 else {
                continue;
            };
            for position in positions {
                let end_sample =
                    (position.sample_index + hop).min(self.buffer.total_samples_written());
                let raw = self
                    .buffer
                    .window_ending_at(end_sample, ANALYSIS_WINDOW_S)?;
                if raw.len() < FULL_WINDOW_SAMPLES {
                    continue;
                }
                let widened: Vec<f64> = raw.into_iter().map(f64::from).collect();
                let center = widened.len() / 2;
                let Some(frame) = extract_harmonic_frame(&widened, rate, center, f0) else {
                    continue;
                };
                let (costs, best) = single_frame_costs(&frame, &self.templates)?;
                self.fold_frame(&costs, &best)?;
            }
        }
        Ok(())
    }

    fn record_silence(&mut self, duration_s: f64) {
        if duration_s.is_finite() && duration_s > 0.0 {
            self.silence_s += duration_s;
            if self.silence_s >= self.config.silence_reset_s && self.voiced_frames > 0 {
                self.reset_accumulated();
            }
        }
    }

    fn fold_frame(
        &mut self,
        costs: &[f64; NUM_SHIFTS],
        best: &[u8; NUM_SHIFTS],
    ) -> Result<(), InvalidArgument> {
        let d = self.decay;
        self.weight_sum = self.weight_sum * d + 1.0;
        self.voiced_frames += 1;

        let rows = self
            .weighted_costs
            .iter_mut()
            .zip(self.weighted_usage.iter_mut());
        for ((sum, usage), (&cost, &winner)) in rows.zip(costs.iter().zip(best)) {
            *sum = *sum * d + cost;
            for u in usage.iter_mut() {
                *u *= d;
            }
            *usage
                .get_mut(usize::from(winner))
                .ok_or(InvalidArgument("invalid template index"))? += 1.0;
        }

        self.block_count = self.block_count.max(1);
        for block in self.blocks.iter_mut().take(self.block_count) {
            for value in block {
                *value *= d;
            }
        }
        let current = self
            .blocks
            .get_mut(self.block_cursor)
            .ok_or(InvalidArgument("invalid jackknife block"))?;
        for (dst, &c) in current.iter_mut().zip(costs) {
            *dst += c;
        }
        self.cur_block_frames += 1;
        if self.cur_block_frames == BLOCK_FRAMES {
            self.cur_block_frames = 0;
            self.block_cursor = (self.block_cursor + 1) % MAX_JACKKNIFE_BLOCKS;
            self.block_count = (self.block_count + 1).min(MAX_JACKKNIFE_BLOCKS);
            self.blocks
                .get_mut(self.block_cursor)
                .ok_or(InvalidArgument("invalid jackknife block"))?
                .fill(0.0);
        }
        Ok(())
    }

    fn jackknife_uncertainty_pct(&self) -> Option<f64> {
        // Omit the current block, even immediately after the cursor wraps.
        let count = self.block_count.checked_sub(1)?;
        if count < MIN_JACKKNIFE_BLOCKS {
            return None;
        }
        let completed = self
            .blocks
            .iter()
            .take(self.block_count)
            .enumerate()
            .filter(|(i, _)| *i != self.block_cursor);
        let mut thetas = [0.0; MAX_JACKKNIFE_BLOCKS];
        let mut mean = 0.0;
        for (theta, (_, block)) in thetas.iter_mut().zip(completed) {
            let mut leave_out = self.weighted_costs;
            for (dst, &value) in leave_out.iter_mut().zip(block) {
                *dst = (*dst - value).max(0.0);
            }
            *theta = estimate_shift(&leave_out);
            mean += *theta;
        }
        mean /= count as f64;
        let mut sq = 0.0;
        for th in thetas.iter().take(count) {
            let diff = *th - mean;
            sq += diff * diff;
        }
        let se_bins = libm::sqrt(((count - 1) as f64 / count as f64) * sq);
        let pct = (libm::exp(se_bins * du()) - 1.0) * 100.0;
        Some(python_round(pct, 2))
    }

    /// Current live `resonance_scale` estimate with confidence and gating reasons.
    pub fn metrics(&self) -> RealtimeResonanceScaleEstimate {
        let voiced_s = self.voiced_frames as f64 * HOP_S;
        if self.voiced_frames == 0 {
            return RealtimeResonanceScaleEstimate::unavailable("warming_up", 0.0);
        }
        if self.voiced_frames < self.config.min_voiced_frames {
            return RealtimeResonanceScaleEstimate {
                confidence: "unavailable",
                reasons: vec!["warming_up", "insufficient_voiced_frames"],
                scale: None,
                uncertainty_pct: None,
                voiced_s: python_round(voiced_s, 2),
                template_variety: None,
                margin: None,
                fit_rms_db: None,
            };
        }

        let best_idx = argmin(&self.weighted_costs);
        if best_idx == 0 || best_idx == NUM_SHIFTS - 1 {
            return RealtimeResonanceScaleEstimate::unavailable("scale_out_of_range", voiced_s);
        }

        let shift = estimate_shift(&self.weighted_costs);
        let col = (shift.round_ties_even() as i32 + MAX_SHIFT) as usize;
        let Some((usage, cost)) = self
            .weighted_usage
            .get(col)
            .zip(self.weighted_costs.get(col))
        else {
            return RealtimeResonanceScaleEstimate::unavailable("scale_out_of_range", voiced_s);
        };

        let mut entropy = 0.0;
        let inv_w = 1.0 / self.weight_sum;
        for &u in usage {
            let p = u * inv_w;
            if p > 0.0 {
                entropy -= p * libm::log(p);
            }
        }
        let variety = python_round(libm::exp(entropy), 2);
        let Some(shape) = curve_shape(&self.weighted_costs) else {
            return RealtimeResonanceScaleEstimate::unavailable("scale_out_of_range", voiced_s);
        };
        let margin = python_round(shape.margin, 3);
        let fit_rms_db = python_round(libm::sqrt((cost * inv_w).max(0.0)), 2);

        if variety < self.config.min_template_variety {
            return RealtimeResonanceScaleEstimate {
                confidence: "unavailable",
                reasons: vec!["too_little_sound_variety"],
                scale: None,
                uncertainty_pct: None,
                voiced_s: python_round(voiced_s, 2),
                template_variety: Some(variety),
                margin: Some(margin),
                fit_rms_db: Some(fit_rms_db),
            };
        }
        if shape.margin < self.config.min_margin {
            return RealtimeResonanceScaleEstimate {
                confidence: "unavailable",
                reasons: vec!["competing_scale_minimum"],
                scale: None,
                uncertainty_pct: None,
                voiced_s: python_round(voiced_s, 2),
                template_variety: Some(variety),
                margin: Some(margin),
                fit_rms_db: Some(fit_rms_db),
            };
        }

        let scale = python_round(scale_of(shift), 4);
        let uncertainty_pct = self.jackknife_uncertainty_pct();
        let steady = self.voiced_frames >= self.config.steady_voiced_frames;
        let confidence = if !steady {
            "low"
        } else if shape.margin >= 0.45 && variety >= 10.0 {
            "high"
        } else {
            "moderate"
        };
        let mut reasons = vec!["live_preview", "trailing_window"];
        if !steady {
            reasons.push("warming_up");
        }

        RealtimeResonanceScaleEstimate {
            confidence,
            reasons,
            scale: Some(scale),
            uncertainty_pct,
            voiced_s: python_round(voiced_s, 2),
            template_variety: Some(variety),
            margin: Some(margin),
            fit_rms_db: Some(fit_rms_db),
        }
    }
}

/// Decimator + accumulator wrapper owned by `StreamingAnalyzer` when `resonance_scale` is enabled.
#[derive(Debug)]
pub enum ResonanceScaleRunner {
    Below16k,
    Active {
        decimator: StreamingDecimator,
        accumulator: Box<StreamingResonanceScaleAccumulator>,
    },
}

impl ResonanceScaleRunner {
    /// # Errors
    /// Propagates decimator or accumulator initialization errors for supported rates.
    pub fn new(sample_rate_hz: u32) -> Result<Self, InvalidArgument> {
        if sample_rate_hz < RESONANCE_ANALYSIS_RATE_HZ {
            return Ok(Self::Below16k);
        }
        let decimator =
            StreamingDecimator::new(sample_rate_hz, RESONANCE_ANALYSIS_RATE_HZ, DEFAULT_NUM_TAPS)?;
        let accumulator = StreamingResonanceScaleAccumulator::new(
            decimator.output_rate_hz(),
            ResonanceScaleConfig::default(),
        )?;
        Ok(Self::Active {
            decimator,
            accumulator: Box::new(accumulator),
        })
    }

    pub fn metrics(&self) -> RealtimeResonanceScaleEstimate {
        match self {
            Self::Below16k => {
                RealtimeResonanceScaleEstimate::unavailable("sample_rate_below_16khz", 0.0)
            }
            Self::Active { accumulator, .. } => accumulator.metrics(),
        }
    }

    /// # Errors
    /// Propagates [`StreamingResonanceScaleAccumulator::add_samples`] errors.
    pub fn step(
        &mut self,
        hop_samples: &[f64],
        f0_hz: Option<f64>,
        packet_duration_s: f64,
    ) -> Result<(), InvalidArgument> {
        if let Self::Active {
            decimator,
            accumulator,
        } = self
        {
            let decimated = decimator.process(hop_samples);
            accumulator.add_samples(&decimated, f0_hz, packet_duration_s)?;
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn accumulator_warms_up_and_resets_after_silence() {
        let mut acc = StreamingResonanceScaleAccumulator::new(
            SAMPLE_RATE_HZ,
            ResonanceScaleConfig::default(),
        )
        .expect("valid config");
        assert_eq!(acc.metrics().confidence, "unavailable");
        assert_eq!(acc.metrics().reasons, vec!["warming_up"]);

        // Feed 0.5 s of a multi-harmonic buzz at 150 Hz.
        let n = SAMPLE_RATE_HZ as usize / 2;
        let mut buf = vec![0.0f32; n];
        for (i, sample) in buf.iter_mut().enumerate() {
            let t = i as f64 / f64::from(SAMPLE_RATE_HZ);
            let mut s = 0.0;
            for k in 1..=20 {
                s += libm::sin(2.0 * core::f64::consts::PI * 150.0 * k as f64 * t) / k as f64;
            }
            *sample = (s * 0.2) as f32;
        }
        acc.add_samples(&buf, Some(150.0), 0.5).expect("add");
        assert!(acc.voiced_frames > 0);

        // 10 s of silence resets accumulated voiced frames.
        acc.add_samples(&[], None, 10.0).expect("silence");
        assert_eq!(acc.voiced_frames, 0);
        assert_eq!(acc.metrics().reasons, vec!["warming_up"]);
    }
}
