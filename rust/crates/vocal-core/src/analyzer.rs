//! Live levels use the capture clock. Pitch-dependent metrics use finalized frame centers.

use std::collections::VecDeque;

use crate::InvalidArgument;
use crate::config::AnalyzerConfig;
use crate::exercise_scoring::{
    ExerciseFrame, ExerciseFrameScore, ExerciseMetric, score_exercise_frame,
};
use crate::levels::{DEFAULT_CLIPPING_THRESHOLD, DEFAULT_SILENCE_RMS, compute_level_metrics};
use crate::memo::{Caches, with_caches};
use crate::numeric::mean;
use crate::packet::{FrameMetrics, InputMetrics, Packet, Status};
use crate::pitch::{
    FRAME_PERIODICITY_VOICED_THRESHOLD, PITCH_PREVIEW_SOURCE, PitchEstimate, frame_periodicity_at,
};
use crate::prob_pitch::{
    DEFAULT_PROB_PITCH_HOP_S, DEFAULT_PROB_PITCH_LAG_FRAMES, DEFAULT_PROB_PITCH_WINDOW_S,
    ProbPitchConfig,
};
use crate::prob_pitch_stream::FixedLagPitchSmoother;
use crate::quality::{
    DEFAULT_PERIODICITY_FLOOR, MIN_QUALITY_WINDOW_S, RealtimeQualityEstimate, estimate_live_quality,
};
use crate::resampling::{DEFAULT_NUM_TAPS, RESONANCE_ANALYSIS_RATE_HZ, StreamingDecimator};
use crate::resonance::{RealtimeResonanceEstimate, ResonanceConfig, StreamingResonanceAccumulator};
use crate::resonance_scale_stream::ResonanceScaleRunner;
use crate::ring_buffer::{FramePosition, FrameScheduler, MonoRingBuffer};
use crate::rolling_stats::{DEFAULT_MIN_VOICED_FRAMES, RollingPitchStats};
use crate::rounding::python_round;
use crate::sibilants::{RealtimeSibilantEstimate, StreamingSibilantAccumulator};
use crate::voicing_gate::{NOISE_FLOOR_MIN_RMS, VoicingGate, VoicingGateConfig};

pub const QUALITY_WINDOW_S: f64 = 0.120;
pub const RESONANCE_WINDOW_S: f64 = 0.300;
pub const SIBILANT_FRAME_S: f64 = 0.025;

// A near-repeat at half the selected period also supports the octave above.
const AMBIGUOUS_HALF_PERIOD: f64 = 0.95;

/// A float32 window as the float64 array NumPy's estimators compute on.
fn widen(samples: &[f32]) -> Vec<f64> {
    samples.iter().map(|&sample| f64::from(sample)).collect()
}

/// The level the voicing gate compares: RMS about the mean of `around`, so a sound card's
/// constant offset reads neither as a room nor as a voice. The room's short hop and the
/// voice's longer window share one mean, or slow rumble would count in only one of them.
fn gate_rms(samples: &[f32], around: &[f32]) -> f64 {
    if samples.is_empty() || around.is_empty() {
        return 0.0;
    }
    let offset = mean(&widen(around));
    let centered: Vec<f64> = samples.iter().map(|&s| f64::from(s) - offset).collect();
    mean(&centered.iter().map(|x| x * x).collect::<Vec<_>>()).sqrt()
}

/// `StreamingAnalyzer`: single-owner streaming state over mono PCM.
#[derive(Debug)]
pub struct StreamingAnalyzer {
    config: AnalyzerConfig,
    voicing_gate: VoicingGate,
    buffer: MonoRingBuffer,
    scheduler: FrameScheduler,
    rolling_pitch: RollingPitchStats,
    pitch: Option<FixedLagPitchSmoother>,
    pitch_fed_samples: u64,
    pitch_clock: VecDeque<FramePosition>,
    last_pitch: Option<(f64, u64, PitchEstimate)>,
    pitch_window_s: f64,
    sibilants: StreamingSibilantAccumulator,
    resonance: Option<(StreamingDecimator, StreamingResonanceAccumulator)>,
    resonance_scale: Option<ResonanceScaleRunner>,
    resonance_scale_fed_samples: u64,
    caches: Caches,
}

impl StreamingAnalyzer {
    /// Construct a single stream from a validated [`AnalyzerConfig`].
    ///
    /// # Errors
    /// Returns an error if a buffer or an enabled estimator cannot support the
    /// configured rate, timing or pitch range.
    pub fn new(config: AnalyzerConfig) -> Result<Self, InvalidArgument> {
        let rate = config.sample_rate_hz;
        let scheduler = FrameScheduler::new(rate, config.packet_duration_s)?;
        let gate_config = VoicingGateConfig {
            min_level_dbfs: config.min_level_dbfs,
            packet_duration_s: config.packet_duration_s,
            sample_rate_hz: rate,
        };
        let resonance = if config.enabled("resonance") {
            let decimator =
                StreamingDecimator::new(rate, RESONANCE_ANALYSIS_RATE_HZ, DEFAULT_NUM_TAPS)?;
            let accumulator = StreamingResonanceAccumulator::new(
                decimator.output_rate_hz(),
                ResonanceConfig::default(),
            )?;
            Some((decimator, accumulator))
        } else {
            None
        };
        let resonance_scale = if config.enabled("resonance_scale") {
            Some(ResonanceScaleRunner::new(rate)?)
        } else {
            None
        };
        let pitch_window_s = DEFAULT_PROB_PITCH_WINDOW_S.max(
            (libm::ceil(2.0 * f64::from(rate) / config.pitch_floor_hz) + 4.0) / f64::from(rate),
        );
        let pitch = if config.enabled("pitch")
            || config.enabled("rolling_pitch")
            || resonance_scale.is_some()
        {
            if pitch_window_s > 1.0 {
                return Err(InvalidArgument(
                    "pitch_floor_hz requires a window longer than one second",
                ));
            }
            let options = ProbPitchConfig {
                pitch_floor_hz: config.pitch_floor_hz,
                pitch_ceiling_hz: config.pitch_ceiling_hz,
                window_s: pitch_window_s,
                ..Default::default()
            };
            Some(FixedLagPitchSmoother::new(
                rate,
                options,
                DEFAULT_PROB_PITCH_LAG_FRAMES,
            )?)
        } else {
            None
        };
        // Include the packet containing the center and a split packet that
        // advances the scheduler before enough samples arrive for another hop.
        let lag_s = DEFAULT_PROB_PITCH_LAG_FRAMES as f64 * DEFAULT_PROB_PITCH_HOP_S;
        let clock_slots = if pitch.is_some() {
            let hop_s = scheduler.hop_samples() as f64 / f64::from(rate);
            libm::ceil((lag_s + pitch_window_s / 2.0) / hop_s) as usize + 2
        } else {
            0
        };
        Ok(Self {
            voicing_gate: VoicingGate::new(gate_config, DEFAULT_PROB_PITCH_WINDOW_S)?,
            buffer: MonoRingBuffer::new(
                rate,
                config.rolling_window_s.max(1.0) + RESONANCE_WINDOW_S,
            )?,
            scheduler,
            rolling_pitch: RollingPitchStats::new(
                config.rolling_window_s,
                DEFAULT_MIN_VOICED_FRAMES,
            )?,
            pitch,
            pitch_fed_samples: 0,
            pitch_clock: VecDeque::with_capacity(clock_slots),
            last_pitch: None,
            pitch_window_s,
            sibilants: StreamingSibilantAccumulator::new(rate, config.rolling_window_s)?,
            resonance,
            resonance_scale,
            resonance_scale_fed_samples: 0,
            config,
            caches: Caches::default(),
        })
    }

    pub fn config(&self) -> &AnalyzerConfig {
        &self.config
    }

    /// `accept_samples`: accept one source chunk and return packets for crossed frame
    /// boundaries. `clock` reads the host's monotonic time in milliseconds.
    ///
    /// # Errors
    /// Rejects a rate mismatch, non-finite audio or an invalid source timestamp before
    /// consuming samples. Estimator and latency errors can occur after consumption.
    pub fn accept_samples(
        &mut self,
        samples: &[f32],
        sample_rate_hz: u32,
        timestamp_s: f64,
        clock: &mut dyn FnMut() -> f64,
    ) -> Result<Vec<Packet>, InvalidArgument> {
        if sample_rate_hz != self.config.sample_rate_hz {
            return Err(InvalidArgument(
                "sample_rate_hz must match RealtimeConfig.sample_rate_hz",
            ));
        }
        if !samples.iter().all(|sample| sample.is_finite()) {
            return Err(InvalidArgument("samples must be finite"));
        }
        let mut caches = core::mem::take(&mut self.caches);
        let packets = with_caches(&mut caches, || {
            self.analyze(samples, sample_rate_hz, timestamp_s, clock)
        });
        self.caches = caches;
        packets
    }

    fn analyze(
        &mut self,
        mut samples: &[f32],
        sample_rate_hz: u32,
        timestamp_s: f64,
        clock: &mut dyn FnMut() -> f64,
    ) -> Result<Vec<Packet>, InvalidArgument> {
        let rate = f64::from(sample_rate_hz);
        let positions = self.scheduler.accept(samples.len() as u64, timestamp_s)?;

        let mut packets = Vec::with_capacity(positions.len());
        for position in positions {
            let frame_started = clock();
            let remaining = self.scheduler.samples_seen() - position.sample_index;
            let end_sample = position.sample_index + remaining.min(self.scheduler.hop_samples());
            // Drain long chunks by hop so future samples cannot evict a pending window.
            let (hop, rest) = end_sample
                .checked_sub(self.buffer.total_samples_written())
                .and_then(|count| usize::try_from(count).ok())
                .and_then(|count| samples.split_at_checked(count))
                .ok_or(InvalidArgument("scheduled frame outside input chunk"))?;
            self.buffer.append(hop, timestamp_s)?;
            samples = rest;
            let frame_samples = self
                .buffer
                .window_ending_at(end_sample, self.config.packet_duration_s)?;
            let levels = compute_level_metrics(
                &frame_samples,
                DEFAULT_SILENCE_RMS,
                DEFAULT_CLIPPING_THRESHOLD,
            )?;
            let input = InputMetrics {
                sample_count: levels.sample_count,
                duration_s: levels.sample_count as f64 / f64::from(sample_rate_hz),
                rms: levels.rms,
                peak: levels.peak,
                clipping_fraction: levels.clipping_fraction,
                is_silence: levels.is_silence,
            };
            let pitch_for_output =
                self.config.enabled("pitch") || self.config.enabled("rolling_pitch");
            let pitch = self.advance_pitch(end_sample, position)?;
            if pitch.is_some() {
                self.last_pitch = pitch;
            }
            let output = self.last_pitch.filter(|_| pitch_for_output);
            let frame_time = match output {
                Some((time, _, _)) => time,
                None if pitch_for_output => self.pitch_source()?.timestamp_s,
                None => position.timestamp_s,
            };
            let estimate = output.as_ref().map(|(_, _, estimate)| estimate);
            let mut frame = FrameMetrics::from_levels_and_pitch(
                frame_time,
                self.config.packet_duration_s,
                &levels,
                estimate,
            );
            if pitch_for_output && output.is_none() {
                frame.reasons = vec!["live_preview", "warming_up"];
            }
            // Digital silence can last past the seed window while a microphone opens.
            if self.voicing_gate.needs_seed() {
                self.voicing_gate.observe(
                    gate_rms(&frame_samples, &frame_samples),
                    false,
                    end_sample,
                );
            } else if let Some((_, center, p)) = pitch {
                let hop = self
                    .buffer
                    .window_ending_at(center, self.config.packet_duration_s)?;
                let window_end = center + libm::round(self.pitch_window_s * 0.5 * rate) as u64;
                let window = self
                    .buffer
                    .window_ending_at(window_end, self.pitch_window_s)?;
                // A constant hop is digital silence, even where its window reaches sound.
                let own = gate_rms(&hop, &hop);
                let rms = if own > NOISE_FLOOR_MIN_RMS {
                    gate_rms(&hop, &window)
                } else {
                    own
                };
                self.voicing_gate.observe(rms, p.voiced, center);
            } else if self.pitch.is_none() || end_sample <= (rate * self.pitch_window_s) as u64 {
                self.voicing_gate.observe(
                    gate_rms(&frame_samples, &frame_samples),
                    false,
                    end_sample,
                );
            }
            let rolling = self
                .config
                .enabled("rolling_pitch")
                .then(|| self.rolling_pitch.rolling_metrics());
            let sibilants = if pitch_for_output && pitch.is_none() {
                self.config
                    .enabled("sibilants")
                    .then(|| self.sibilants.metrics())
            } else {
                let end = output.map_or(end_sample, |(_, center, _)| center);
                self.sibilants_if_enabled(end, estimate)?
            };
            let quality = self.quality_if_enabled(end_sample)?;
            let resonance = self.resonance_if_enabled(&frame_samples)?;
            let resonance_scale = self
                .resonance_scale
                .as_ref()
                .map(ResonanceScaleRunner::metrics);
            let exercise = self.exercise_score(position.timestamp_s, &frame, resonance.as_ref());
            let analysis_latency_ms = python_round(clock() - frame_started, 3);
            if analysis_latency_ms < 0.0 {
                self.buffer.append(samples, timestamp_s)?;
                return Err(InvalidArgument("analysis_latency_ms must be non-negative"));
            }
            packets.push(Packet {
                packet_index: position.packet_index,
                timestamp_s: position.timestamp_s,
                input,
                frame,
                rolling,
                sibilants,
                quality,
                resonance,
                resonance_scale,
                exercise,
                status: Status {
                    analysis_latency_ms,
                    queue_depth: 0,
                    dropped_packets: 0,
                    dropped_samples: 0,
                    reasons: Vec::new(),
                },
            });
        }
        self.buffer.append(samples, timestamp_s)?;
        Ok(packets)
    }

    fn pitch_source(&self) -> Result<FramePosition, InvalidArgument> {
        self.pitch_clock
            .front()
            .copied()
            .ok_or(InvalidArgument("missing pitch frame position"))
    }

    fn advance_pitch(
        &mut self,
        end_sample: u64,
        position: FramePosition,
    ) -> Result<Option<(f64, u64, PitchEstimate)>, InvalidArgument> {
        let Some(smoother) = &mut self.pitch else {
            return Ok(None);
        };
        self.pitch_clock.push_back(position);
        let fresh = self
            .buffer
            .samples_range(self.pitch_fed_samples, end_sample);
        self.pitch_fed_samples = end_sample;
        let rate = self.config.sample_rate_hz;
        let hz = f64::from(rate);
        let mut latest = None;
        for point in smoother.push_samples(&widen(&fresh))? {
            let center = libm::round(point.time_s * hz) as u64;
            let window_end = libm::round((point.time_s + self.pitch_window_s * 0.5) * hz) as u64;
            let window = self
                .buffer
                .window_ending_at(window_end, self.pitch_window_s)?;
            let voiced =
                point.voiced && gate_rms(&window, &window) > self.voicing_gate.min_voiced_rms();
            let f0_hz = point.f0_hz.filter(|_| voiced);
            let ambiguous = if let Some(f0) = f0_hz {
                2.0 * f0 <= self.config.pitch_ceiling_hz
                    && frame_periodicity_at(&widen(&window), rate, 2.0 * f0)?
                        >= AMBIGUOUS_HALF_PERIOD
            } else {
                false
            };
            let estimate = PitchEstimate {
                f0_hz: f0_hz.map(|f0| python_round(f0, 2)),
                confidence: if voiced { point.confidence } else { 0.0 },
                voiced,
                window_duration_s: self.pitch_window_s,
                source: PITCH_PREVIEW_SOURCE,
                prior_override: ambiguous,
            };
            // The current packet can follow a transport gap that occurred after the
            // decoded center. Use the clock of the packet containing that center.
            while self
                .pitch_clock
                .get(1)
                .is_some_and(|p| p.sample_index <= center)
            {
                self.pitch_clock.pop_front();
            }
            let source = self.pitch_source()?;
            let time = source.timestamp_s + (point.time_s - source.sample_index as f64 / hz);
            if self.config.enabled("rolling_pitch") {
                self.rolling_pitch.add(time, &estimate)?;
            }
            if let Some(runner) = &mut self.resonance_scale {
                // The scale runner centers its own 50 ms harmonic window on this F0.
                let harmonic_end = center + libm::round(0.025 * hz) as u64;
                let audio = self
                    .buffer
                    .samples_range(self.resonance_scale_fed_samples, harmonic_end);
                self.resonance_scale_fed_samples = harmonic_end;
                runner.step(
                    &widen(&audio),
                    f0_hz.filter(|_| !ambiguous),
                    audio.len() as f64 / hz,
                )?;
            }
            latest = Some((time, center, estimate));
        }
        Ok(latest)
    }

    fn sibilants_if_enabled(
        &mut self,
        end_sample: u64,
        pitch: Option<&PitchEstimate>,
    ) -> Result<Option<RealtimeSibilantEstimate>, InvalidArgument> {
        if !self.config.enabled("sibilants") {
            return Ok(None);
        }
        let rate = self.config.sample_rate_hz;
        let frame = widen(&self.buffer.window_ending_at(end_sample, SIBILANT_FRAME_S)?);
        let start_sample = end_sample.saturating_sub(frame.len() as u64);
        let start_time_s = start_sample as f64 / f64::from(rate);
        let is_voiced = match pitch {
            Some(pitch) if pitch.voiced => match pitch.f0_hz {
                Some(f0_hz) => {
                    frame_periodicity_at(&frame, rate, f0_hz)? >= FRAME_PERIODICITY_VOICED_THRESHOLD
                }
                None => false,
            },
            _ => false,
        };
        self.sibilants
            .add_samples(&frame, start_time_s, is_voiced)?;
        Ok(Some(self.sibilants.metrics()))
    }

    fn quality_if_enabled(
        &self,
        end_sample: u64,
    ) -> Result<Option<RealtimeQualityEstimate>, InvalidArgument> {
        if !self.config.enabled("quality") {
            return Ok(None);
        }
        let window = widen(&self.buffer.window_ending_at(end_sample, QUALITY_WINDOW_S)?);
        estimate_live_quality(
            &window,
            self.config.sample_rate_hz,
            MIN_QUALITY_WINDOW_S,
            DEFAULT_PERIODICITY_FLOOR,
        )
        .map(Some)
    }

    fn resonance_if_enabled(
        &mut self,
        hop_samples: &[f32],
    ) -> Result<Option<RealtimeResonanceEstimate>, InvalidArgument> {
        let min_rms = self.voicing_gate.min_voiced_rms();
        let Some((decimator, accumulator)) = self.resonance.as_mut() else {
            return Ok(None);
        };
        accumulator.add_samples(&decimator.process(&widen(hop_samples)), min_rms)?;
        Ok(Some(accumulator.metrics()))
    }

    fn exercise_score(
        &self,
        timestamp_s: f64,
        frame: &FrameMetrics,
        resonance: Option<&RealtimeResonanceEstimate>,
    ) -> Option<ExerciseFrameScore> {
        let exercise = self.config.exercise.as_ref()?;
        Some(score_exercise_frame(
            &exercise.definition,
            &ExerciseFrame {
                timestamp_s: if exercise.definition.metric == ExerciseMetric::PitchHz {
                    frame.timestamp_s
                } else {
                    timestamp_s
                },
                voiced: frame.voiced,
                pitch_ambiguous: frame.reasons.contains(&"pitch_ambiguous"),
                f0_hz: frame.f0_hz,
                formant_dispersion_hz: resonance.and_then(|r| r.formant_dispersion_hz),
            },
        ))
    }
}

#[cfg(test)]
mod tests;
