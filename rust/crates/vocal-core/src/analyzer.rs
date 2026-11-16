//! The live analyzer: one source chunk in, the packets for its crossed frame boundaries
//! out.
//!
//! Port of `StreamingAnalyzer` (`src/vocal_analyzer/realtime/analyzer.py`): the ring
//! buffer and scheduler, the voicing gate, the pitch continuity prior with its bounded
//! override and spectral-conflict states, the two-tier voicing acceptance with its
//! trusted anchors, and each metric in the reference's call order (the gate observes a
//! packet after its frame metrics, before the rolling stats). The constants and their
//! rationale are the reference's; the comments there explain them.
//!
//! The reference times each packet with `time.perf_counter()`; here the host supplies the
//! clock, in milliseconds, and a packet's latency is `round(end - start, 3)`. Its
//! estimators read float32 windows that NumPy widens to float64, as `widen` does.

use std::collections::VecDeque;

use crate::InvalidArgument;
use crate::config::AnalyzerConfig;
use crate::exercise_scoring::{ExerciseFrame, ExerciseFrameScore, score_exercise_frame};
use crate::levels::{
    DEFAULT_CLIPPING_THRESHOLD, DEFAULT_SILENCE_RMS, LevelMetrics, compute_level_metrics,
};
use crate::memo::{Caches, with_caches};
use crate::numeric::median;
use crate::packet::{FrameMetrics, InputMetrics, Packet, Status};
use crate::pitch::{
    DEFAULT_MIN_CONFIDENCE, FRAME_PERIODICITY_VOICED_THRESHOLD, PitchEstimate, PitchOptions,
    estimate_f0, frame_periodicity_at, has_lower_octave_spectral_support,
};
use crate::quality::{
    DEFAULT_PERIODICITY_FLOOR, MIN_QUALITY_WINDOW_S, RealtimeQualityEstimate, estimate_live_quality,
};
use crate::resampling::{DEFAULT_NUM_TAPS, RESONANCE_ANALYSIS_RATE_HZ, StreamingDecimator};
use crate::resonance::{RealtimeResonanceEstimate, ResonanceConfig, StreamingResonanceAccumulator};
use crate::ring_buffer::{FrameScheduler, MonoRingBuffer};
use crate::rolling_stats::{DEFAULT_MIN_VOICED_FRAMES, RealtimeRollingMetrics, RollingPitchStats};
use crate::rounding::python_round;
use crate::sibilants::{RealtimeSibilantEstimate, StreamingSibilantAccumulator};
use crate::voicing_gate::{VoicingGate, VoicingGateConfig};

pub const PITCH_WINDOW_S: f64 = 0.080;
pub const QUALITY_WINDOW_S: f64 = 0.120;
pub const RESONANCE_WINDOW_S: f64 = 0.300;
pub const SIBILANT_FRAME_S: f64 = 0.025;
pub const PITCH_PRIOR_MAX_SILENCE_S: f64 = 0.300;
pub const PITCH_PRIOR_MAX_OVERRIDE_S: f64 = 0.100;
pub const PITCH_OCTAVE_RATIO_MIN: f64 = 1.8;
pub const PITCH_OCTAVE_RATIO_MAX: f64 = 2.2;
pub const PITCH_SPECTRAL_CONFLICT_MAX_S: f64 = 1.0;
pub const PITCH_STANDALONE_CONFIDENCE: f64 = 0.75;
pub const PITCH_CONTEXT_MARGIN: f64 = 1.4;
pub const PITCH_CONTEXT_ANCHORS: usize = 3;

/// A float32 window as the float64 array NumPy's estimators compute on.
fn widen(samples: &[f32]) -> Vec<f64> {
    samples.iter().map(|&sample| f64::from(sample)).collect()
}

fn within(ratio: Option<f64>, low: f64, high: f64) -> bool {
    ratio.is_some_and(|ratio| low <= ratio && ratio <= high)
}

/// `_confidence_label`.
fn confidence_label(confidence: f64, voiced: bool) -> &'static str {
    if !voiced {
        "unavailable"
    } else if confidence >= 0.70 {
        "high"
    } else if confidence >= 0.40 {
        "moderate"
    } else {
        "low"
    }
}

/// `StreamingAnalyzer`: single-owner streaming state over mono PCM.
#[derive(Debug)]
pub struct StreamingAnalyzer {
    config: AnalyzerConfig,
    voicing_gate: VoicingGate,
    buffer: MonoRingBuffer,
    scheduler: FrameScheduler,
    rolling_pitch: RollingPitchStats,
    pitch_prior_f0: Option<f64>,
    pitch_prior_silence_s: f64,
    pitch_prior_override_s: f64,
    pitch_spectral_conflict_f0: Option<f64>,
    pitch_spectral_conflict_s: f64,
    pitch_trusted_f0s: VecDeque<f64>,
    sibilants: StreamingSibilantAccumulator,
    resonance: Option<(StreamingDecimator, StreamingResonanceAccumulator)>,
    caches: Caches,
}

impl StreamingAnalyzer {
    pub fn new(config: AnalyzerConfig) -> Result<Self, InvalidArgument> {
        let rate = config.sample_rate_hz;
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
        Ok(Self {
            voicing_gate: VoicingGate::new(gate_config, PITCH_WINDOW_S)?,
            buffer: MonoRingBuffer::new(
                rate,
                config.rolling_window_s.max(RESONANCE_WINDOW_S).max(1.0),
            )?,
            scheduler: FrameScheduler::new(rate, config.packet_duration_s)?,
            rolling_pitch: RollingPitchStats::new(
                config.rolling_window_s,
                DEFAULT_MIN_VOICED_FRAMES,
            )?,
            pitch_prior_f0: None,
            pitch_prior_silence_s: 0.0,
            pitch_prior_override_s: 0.0,
            pitch_spectral_conflict_f0: None,
            pitch_spectral_conflict_s: 0.0,
            pitch_trusted_f0s: VecDeque::with_capacity(PITCH_CONTEXT_ANCHORS),
            sibilants: StreamingSibilantAccumulator::new(rate, config.rolling_window_s)?,
            resonance,
            config,
            caches: Caches::default(),
        })
    }

    pub fn config(&self) -> &AnalyzerConfig {
        &self.config
    }

    /// `accept_samples`: accept one source chunk and return packets for crossed frame
    /// boundaries. `clock` reads the host's monotonic time in milliseconds.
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
        samples: &[f32],
        sample_rate_hz: u32,
        timestamp_s: f64,
        clock: &mut dyn FnMut() -> f64,
    ) -> Result<Vec<Packet>, InvalidArgument> {
        self.buffer.append(samples, timestamp_s)?;
        let positions = self.scheduler.accept(samples.len() as u64, timestamp_s)?;

        let mut packets = Vec::with_capacity(positions.len());
        for position in positions {
            let frame_started = clock();
            let end_sample = (position.sample_index + self.scheduler.hop_samples())
                .min(self.buffer.total_samples_written());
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
            let pitch = self.estimate_pitch_if_enabled(end_sample)?;
            let frame = self.frame_metrics(position.timestamp_s, &levels, pitch.as_ref());
            self.voicing_gate
                .observe(levels.rms, frame.voiced, end_sample);
            let rolling = self.rolling_metrics_if_enabled(position.timestamp_s, pitch.as_ref())?;
            let sibilants = self.sibilants_if_enabled(end_sample, pitch.as_ref())?;
            let quality = self.quality_if_enabled(end_sample)?;
            let resonance = self.resonance_if_enabled(&frame_samples)?;
            let exercise = self.exercise_score(position.timestamp_s, &frame, resonance.as_ref());
            let analysis_latency_ms = python_round(clock() - frame_started, 3);
            if analysis_latency_ms < 0.0 {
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
        Ok(packets)
    }

    fn free_estimate(
        &self,
        window: &[f64],
        min_rms: f64,
        previous_f0_hz: Option<f64>,
    ) -> Result<PitchEstimate, InvalidArgument> {
        let options = PitchOptions {
            pitch_floor_hz: self.config.pitch_floor_hz,
            pitch_ceiling_hz: self.config.pitch_ceiling_hz,
            min_confidence: DEFAULT_MIN_CONFIDENCE,
            min_rms,
            previous_f0_hz,
        };
        estimate_f0(window, self.config.sample_rate_hz, &options)
    }

    fn estimate_pitch_if_enabled(
        &mut self,
        end_sample: u64,
    ) -> Result<Option<PitchEstimate>, InvalidArgument> {
        if !self.config.enabled("pitch") && !self.config.enabled("rolling_pitch") {
            return Ok(None);
        }
        let rate = self.config.sample_rate_hz;
        let packet_duration_s = self.config.packet_duration_s;
        let window = widen(&self.buffer.window_ending_at(end_sample, PITCH_WINDOW_S)?);
        let min_rms = self.voicing_gate.min_voiced_rms();
        let mut spectral_conflict_active = self.pitch_spectral_conflict_f0.is_some();
        let mut estimate;
        if let Some(conflict_f0_hz) = self.pitch_spectral_conflict_f0 {
            let released = self.free_estimate(&window, min_rms, None)?;
            let released_ratio = match released.f0_hz {
                Some(f0_hz) if released.voiced => Some(f0_hz / conflict_f0_hz),
                _ => None,
            };
            let free_agrees_with_lower = within(
                released_ratio,
                1.0 / PITCH_CONTEXT_MARGIN,
                PITCH_CONTEXT_MARGIN,
            );
            let still_octave_related = within(
                released_ratio,
                PITCH_OCTAVE_RATIO_MIN,
                PITCH_OCTAVE_RATIO_MAX,
            );
            self.pitch_spectral_conflict_s += packet_duration_s;
            if free_agrees_with_lower
                || !still_octave_related
                || self.pitch_spectral_conflict_s > PITCH_SPECTRAL_CONFLICT_MAX_S
                || !has_lower_octave_spectral_support(&window, rate, conflict_f0_hz)
            {
                self.pitch_spectral_conflict_f0 = None;
                spectral_conflict_active = false;
                estimate = released;
            } else {
                estimate = PitchEstimate {
                    prior_override: true,
                    ..released
                };
            }
        } else {
            estimate = self.free_estimate(&window, min_rms, self.pitch_prior_f0)?;
        }
        if estimate.prior_override && !spectral_conflict_active {
            self.pitch_prior_override_s += packet_duration_s;
            if self.pitch_prior_override_s > PITCH_PRIOR_MAX_OVERRIDE_S {
                let held = estimate;
                self.pitch_prior_f0 = None;
                self.pitch_prior_override_s = 0.0;
                let released = self.free_estimate(&window, min_rms, None)?;
                estimate = released;
                if let (Some(held_f0_hz), Some(released_f0_hz)) = (held.f0_hz, released.f0_hz)
                    && held.voiced
                    && released.voiced
                {
                    let octave_ratio = released_f0_hz / held_f0_hz;
                    if (PITCH_OCTAVE_RATIO_MIN..=PITCH_OCTAVE_RATIO_MAX).contains(&octave_ratio)
                        && has_lower_octave_spectral_support(&window, rate, held_f0_hz)
                    {
                        self.pitch_spectral_conflict_f0 = Some(held_f0_hz);
                        self.pitch_spectral_conflict_s = 0.0;
                        estimate = PitchEstimate {
                            prior_override: true,
                            ..released
                        };
                    }
                }
            }
        } else if !estimate.prior_override {
            self.pitch_prior_override_s = 0.0;
        }
        if let (true, Some(f0_hz)) = (estimate.voiced, estimate.f0_hz) {
            let standalone = estimate.confidence >= PITCH_STANDALONE_CONFIDENCE;
            let anchor = (self.pitch_trusted_f0s.len() == PITCH_CONTEXT_ANCHORS).then(|| {
                let anchors: Vec<f64> = self.pitch_trusted_f0s.iter().copied().collect();
                median(&anchors)
            });
            let ratio = anchor.map(|anchor| f0_hz / anchor);
            let accepted =
                standalone || within(ratio, 1.0 / PITCH_CONTEXT_MARGIN, PITCH_CONTEXT_MARGIN);
            if accepted && standalone && !estimate.prior_override {
                if self.pitch_trusted_f0s.len() == PITCH_CONTEXT_ANCHORS {
                    self.pitch_trusted_f0s.pop_front();
                }
                self.pitch_trusted_f0s.push_back(f0_hz);
            }
            if !accepted {
                estimate = PitchEstimate {
                    f0_hz: None,
                    voiced: estimate.prior_override,
                    ..estimate
                };
            }
        }
        if estimate.voiced {
            if estimate.f0_hz.is_some() {
                self.pitch_prior_f0 = estimate.f0_hz;
            }
            self.pitch_prior_silence_s = 0.0;
        } else {
            self.pitch_prior_silence_s += packet_duration_s;
            if self.pitch_prior_silence_s > PITCH_PRIOR_MAX_SILENCE_S {
                self.pitch_prior_f0 = None;
                self.pitch_prior_override_s = 0.0;
                self.pitch_spectral_conflict_f0 = None;
                self.pitch_trusted_f0s.clear();
            }
        }
        Ok(Some(estimate))
    }

    fn frame_metrics(
        &self,
        timestamp_s: f64,
        levels: &LevelMetrics,
        pitch: Option<&PitchEstimate>,
    ) -> FrameMetrics {
        let mut frame = FrameMetrics {
            timestamp_s,
            duration_s: self.config.packet_duration_s,
            voiced: false,
            confidence: "unavailable",
            reasons: vec!["final_only"],
            f0_hz: None,
            rms_dbfs: levels.rms_dbfs,
            peak_dbfs: levels.peak_dbfs,
            clipping_fraction: levels.clipping_fraction,
        };
        let Some(pitch) = pitch else {
            return frame;
        };
        frame.reasons = vec!["live_preview"];
        if pitch.prior_override && pitch.voiced {
            frame.reasons.push("pitch_ambiguous");
        }
        if levels.clipping_fraction > 0.0 {
            frame.reasons.push("clipping_detected");
        }
        if !pitch.voiced {
            frame.reasons.push("insufficient_signal");
        }
        frame.voiced = pitch.voiced;
        frame.confidence = confidence_label(pitch.confidence, pitch.voiced);
        frame.f0_hz = pitch.f0_hz;
        frame
    }

    fn rolling_metrics_if_enabled(
        &mut self,
        timestamp_s: f64,
        pitch: Option<&PitchEstimate>,
    ) -> Result<Option<RealtimeRollingMetrics>, InvalidArgument> {
        if !self.config.enabled("rolling_pitch") {
            return Ok(None);
        }
        if let Some(pitch) = pitch {
            self.rolling_pitch.add(timestamp_s, pitch)?;
        }
        Ok(Some(self.rolling_pitch.rolling_metrics()))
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
                timestamp_s,
                voiced: frame.voiced,
                pitch_ambiguous: frame.reasons.contains(&"pitch_ambiguous"),
                f0_hz: frame.f0_hz,
                formant_dispersion_hz: resonance.and_then(|r| r.formant_dispersion_hz),
            },
        ))
    }
}
