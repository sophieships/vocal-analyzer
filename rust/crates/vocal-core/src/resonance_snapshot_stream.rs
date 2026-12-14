//! Streaming session wrapper around `crate::resonance_snapshot` for real-time mic capture.

use crate::InvalidArgument;
use crate::json::{Json, object};
use crate::pitch::{PitchOptions, estimate_f0};
use crate::resampling::{DEFAULT_NUM_TAPS, RESONANCE_ANALYSIS_RATE_HZ, StreamingDecimator};
use crate::resonance_snapshot::calibration::{CalibrationError, SnapshotCalibrator};
use crate::resonance_snapshot::{
    PersonalSnapshot, SNAPSHOT_HOP_S, SnapshotMatch, extract_peak_snapped_harmonics,
    match_harmonics,
};
use crate::ring_buffer::{FrameScheduler, MonoRingBuffer};

const SNAPSHOT_MIN_CONFIDENCE: f64 = 0.35;
const SNAPSHOT_MIN_RMS: f64 = 1e-4;
const ANALYSIS_WINDOW_S: f64 = 0.050;
const FULL_WINDOW_SAMPLES: usize = 800;
const BUFFER_DURATION_S: f64 = 0.250;
/// Cap each ring append below `BUFFER_DURATION_S` so large PCM buffers never lose frames.
const MAX_CHUNK_SAMPLES: usize = 1_600;

fn snapshot_pitch_options() -> PitchOptions {
    PitchOptions {
        min_confidence: SNAPSHOT_MIN_CONFIDENCE,
        min_rms: SNAPSHOT_MIN_RMS,
        ..PitchOptions::default()
    }
}

/// Calibrate a [`PersonalSnapshot`] directly from a 16 kHz mono buffer.
///
/// # Errors
/// Returns `insufficient_voiced_frames` when fewer than five voiced frames supply peaks.
pub fn calibrate_snapshot_buffer(
    samples_16k: &[f64],
) -> Result<PersonalSnapshot, CalibrationError> {
    let rate = RESONANCE_ANALYSIS_RATE_HZ;
    let frame_len = 640usize;
    let hop = 320usize;
    let opts = snapshot_pitch_options();
    let mut cal = SnapshotCalibrator::new();
    for (frame, slice) in samples_16k.windows(frame_len).step_by(hop).enumerate() {
        if let Ok(pitch) = estimate_f0(slice, rate, &opts)
            && pitch.voiced
            && pitch.confidence >= SNAPSHOT_MIN_CONFIDENCE
            && let Some(f0) = pitch.f0_hz
            && let Some(obs) = extract_peak_snapped_harmonics(
                samples_16k,
                f64::from(rate),
                frame * hop + frame_len / 2,
                f0,
            )
        {
            cal.add_harmonics(&obs);
        }
    }
    cal.finish()
}

#[derive(Clone, Copy)]
enum Input {
    Live,
    #[cfg(feature = "resonance-replay")]
    Replay {
        pitch: Option<(f64, Option<f64>)>,
    },
}

#[derive(Debug, Default)]
enum Calibration {
    #[default]
    Idle,
    Collecting {
        collector: SnapshotCalibrator,
        previous: Option<PersonalSnapshot>,
    },
    Tracking(PersonalSnapshot),
}

/// Stateful streaming session that decimates mic PCM to 16 kHz, calibrates a personal vowel
/// snapshot on demand, and returns real-time brightness shift estimates (`shift_pct`).
#[derive(Debug)]
pub struct StreamingSnapshotSession {
    decimator: StreamingDecimator,
    rate_16k: u32,
    buffer: MonoRingBuffer,
    scheduler: FrameScheduler,
    calibration: Calibration,
}

impl StreamingSnapshotSession {
    /// # Errors
    /// Rejects source rates below 16 kHz.
    pub fn new(source_rate_hz: u32) -> Result<Self, InvalidArgument> {
        if source_rate_hz < RESONANCE_ANALYSIS_RATE_HZ {
            return Err(InvalidArgument(
                "resonance snapshot requires sample_rate_hz >= 16000",
            ));
        }
        let decimator =
            StreamingDecimator::new(source_rate_hz, RESONANCE_ANALYSIS_RATE_HZ, DEFAULT_NUM_TAPS)?;
        let rate_16k = decimator.output_rate_hz();
        Ok(Self {
            decimator,
            rate_16k,
            buffer: MonoRingBuffer::new(rate_16k, BUFFER_DURATION_S)?,
            scheduler: FrameScheduler::new(rate_16k, SNAPSHOT_HOP_S)?,
            calibration: Calibration::Idle,
        })
    }

    /// Start a contiguous span of audio, keeping the baseline and any calibration
    /// observations. Neither the anti-alias filter nor a frame may span a gap.
    pub fn reset_input(&mut self) {
        self.decimator.reset();
        self.buffer.reset();
        self.scheduler.reset();
    }

    pub fn start_calibration(&mut self) {
        self.reset_input();
        let previous = match std::mem::take(&mut self.calibration) {
            Calibration::Idle => None,
            Calibration::Tracking(snapshot) => Some(snapshot),
            Calibration::Collecting { previous, .. } => previous,
        };
        self.calibration = Calibration::Collecting {
            collector: SnapshotCalibrator::new(),
            previous,
        };
    }

    /// # Errors
    /// Returns `not_calibrating` without an active glide or `insufficient_voiced_frames`
    /// when the glide supplied too few frames to replace the previous snapshot.
    pub fn finish_calibration(&mut self) -> Result<Json, CalibrationError> {
        let Calibration::Collecting {
            collector,
            previous,
        } = &mut self.calibration
        else {
            return Err(CalibrationError::NotCalibrating);
        };
        let result = match collector.finish() {
            Ok(snapshot) => {
                let summary = snapshot.summary_wire();
                self.calibration = Calibration::Tracking(snapshot);
                Ok(summary)
            }
            Err(error) => {
                self.calibration = previous
                    .take()
                    .map_or(Calibration::Idle, Calibration::Tracking);
                Err(error)
            }
        };
        self.reset_input();
        result
    }

    pub fn clear_snapshot(&mut self) {
        self.calibration = Calibration::Idle;
    }

    pub fn has_snapshot(&self) -> bool {
        matches!(
            self.calibration,
            Calibration::Tracking(_)
                | Calibration::Collecting {
                    previous: Some(_),
                    ..
                }
        )
    }

    /// Feed a chunk of mono float32 PCM at `source_rate_hz`; returns the latest frame match JSON
    /// (or calibration progress while calibrating).
    ///
    /// # Errors
    /// Rejects non-finite samples or an invalid sampling clock or pitch window.
    pub fn accept_samples(&mut self, samples: &[f32]) -> Result<Json, InvalidArgument> {
        self.process(samples, Input::Live)
            .map(|(reading, _)| reading)
    }

    /// Replay a snapshot with the original pitch estimator (`None`) or one 20 ms block
    /// paired with its delayed live pitch (frame center in seconds, optional voiced F0).
    /// Delayed pitch selects weighted calibration and common harmonic support.
    /// Glide and trial use separate pitch clocks. The two trial vowels share one clock.
    /// The extra result is the fit gap in dB to the next distinct match.
    ///
    /// # Errors
    /// In addition to [`Self::accept_samples`] errors, rejects an invalid frame
    /// center or a voiced pitch that is non-finite or nonpositive.
    #[cfg(feature = "resonance-replay")]
    pub fn accept_replay(
        &mut self,
        samples: &[f32],
        pitch: Option<(f64, Option<f64>)>,
    ) -> Result<(Json, Option<f64>), InvalidArgument> {
        if let Some((center, f0)) = pitch
            && (!center.is_finite()
                || center < 0.0
                || f0.is_some_and(|hz| !hz.is_finite() || hz <= 0.0))
        {
            return Err(InvalidArgument("invalid live pitch frame"));
        }
        self.process(samples, Input::Replay { pitch })
    }

    fn process(
        &mut self,
        samples: &[f32],
        input: Input,
    ) -> Result<(Json, Option<f64>), InvalidArgument> {
        if !samples.iter().all(|s| s.is_finite()) {
            return Err(InvalidArgument("samples must be finite"));
        }
        let widened_in: Vec<f64> = samples.iter().map(|&s| f64::from(s)).collect();
        let decimated = self.decimator.process(&widened_in);
        let rate = f64::from(self.rate_16k);
        let mut latest = None;
        let opts = snapshot_pitch_options();
        for chunk in decimated.chunks(MAX_CHUNK_SAMPLES) {
            let timestamp_s = self.buffer.total_samples_written() as f64 / rate;
            self.buffer.append(chunk, timestamp_s)?;
            let positions = self.scheduler.accept(chunk.len() as u64, timestamp_s)?;
            #[cfg(feature = "resonance-replay")]
            if let Input::Replay { pitch: Some(_) } = input {
                continue;
            }
            for pos in positions {
                let end_sample = (pos.sample_index + self.scheduler.hop_samples())
                    .min(self.buffer.total_samples_written());
                let raw = self
                    .buffer
                    .window_ending_at(end_sample, ANALYSIS_WINDOW_S)?;
                if raw.len() < FULL_WINDOW_SAMPLES {
                    continue;
                }
                let win: Vec<f64> = raw.into_iter().map(f64::from).collect();
                let estimate = estimate_f0(&win, self.rate_16k, &opts)?;
                let f0 = estimate
                    .f0_hz
                    .filter(|_| estimate.voiced && estimate.confidence >= SNAPSHOT_MIN_CONFIDENCE);
                latest = self.observe(&win, f0, input);
            }
        }

        #[cfg(feature = "resonance-replay")]
        if let Input::Replay {
            pitch: Some((center_s, f0)),
        } = input
        {
            // Pitch arrives after the analysis window. Never substitute the latest
            // samples if the requested window has expired or is still incomplete.
            let center = crate::rounding::round_to_int(center_s * rate)?;
            let half = (FULL_WINDOW_SAMPLES / 2) as i64;
            if center >= half {
                let start = (center - half) as u64;
                let raw = self
                    .buffer
                    .samples_range(start, start + FULL_WINDOW_SAMPLES as u64);
                if raw.len() != FULL_WINDOW_SAMPLES {
                    return Err(InvalidArgument("pitch window outside buffered audio"));
                }
                let win: Vec<f64> = raw.into_iter().map(f64::from).collect();
                latest = self.observe(&win, f0, input);
            }
        }

        let (mode, frames, reading, gap) = match &self.calibration {
            Calibration::Idle => ("idle", 0, Json::Null, None),
            Calibration::Collecting { collector, .. } => {
                ("calibrating", collector.frame_count(), Json::Null, None)
            }
            Calibration::Tracking(_) => {
                let (reading, gap) =
                    latest.map_or((Json::Null, None), |(m, gap)| (m.to_wire(), gap));
                ("tracking", 0, reading, gap)
            }
        };
        Ok((
            object([
                ("mode", Json::Str(mode.to_owned())),
                ("calibration_frames", Json::Int(frames as i64)),
                ("match", reading),
            ]),
            gap,
        ))
    }

    fn observe(
        &mut self,
        win: &[f64],
        f0_hz: Option<f64>,
        input: Input,
    ) -> Option<(SnapshotMatch, Option<f64>)> {
        let Some(f0) = f0_hz else {
            return Some((SnapshotMatch::withheld("unvoiced", 0, 0), None));
        };
        let Some(obs) =
            extract_peak_snapped_harmonics(win, f64::from(self.rate_16k), win.len() / 2, f0)
        else {
            return Some((SnapshotMatch::withheld("too_few_harmonics", 0, 0), None));
        };
        match &mut self.calibration {
            Calibration::Idle => None,
            Calibration::Collecting { collector, .. } => {
                match input {
                    #[cfg(feature = "resonance-replay")]
                    Input::Replay { pitch: Some(_) } => collector.add_weighted_harmonics(&obs),
                    _ => collector.add_harmonics(&obs),
                }
                None
            }
            Calibration::Tracking(snapshot) => Some(match input {
                Input::Live => (match_harmonics(&obs, snapshot), None),
                #[cfg(feature = "resonance-replay")]
                Input::Replay { pitch } => {
                    crate::resonance_snapshot::match_replay(&obs, snapshot, pitch.is_some())
                }
            }),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn synth_vowel_glide(f0_start: f64, f0_end: f64, scale: f64, duration_s: f64) -> Vec<f64> {
        let sr = f64::from(RESONANCE_ANALYSIS_RATE_HZ);
        let n = (sr * duration_s) as usize;
        let formants = [
            (700.0 * scale, 90.0),
            (1200.0 * scale, 120.0),
            (2600.0 * scale, 160.0),
        ];
        let mut out = vec![0.0f64; n];
        let mut phase = 0.0;
        for (i, sample) in out.iter_mut().enumerate() {
            let frac = i as f64 / n as f64;
            let f0 = f0_start + (f0_end - f0_start) * frac;
            phase += 2.0 * core::f64::consts::PI * f0 / sr;
            let mut s = 0.0;
            for k in 1..=28 {
                let fk = k as f64 * f0;
                if fk > 5000.0 {
                    break;
                }
                let mut gain = 1.0 / (k as f64);
                for &(fc, bw) in &formants {
                    let df = (fk - fc) / bw;
                    gain += 4.0 / (1.0 + df * df);
                }
                s += gain * libm::sin(k as f64 * phase);
            }
            *sample = s * 0.02;
        }
        out
    }

    #[cfg(feature = "resonance-replay")]
    #[test]
    fn replay_matches_the_delayed_pitch_to_the_vowel_even_after_silence() {
        use crate::analyzer::StreamingAnalyzer;
        use crate::config::AnalyzerConfig;
        fn replay(session: &mut StreamingSnapshotSession, audio: &[f64]) -> Json {
            let config = AnalyzerConfig::from_json(
                r#"{"schema_version":"realtime-config-v1","sample_rate_hz":16000,
                    "enabled_metrics":["levels","pitch"]}"#,
            )
            .unwrap();
            let mut live = StreamingAnalyzer::new(config).unwrap();
            let mut last = Json::Null;
            for (i, block) in audio.as_chunks::<320>().0.iter().enumerate() {
                let pcm: Vec<_> = block.iter().map(|&x| x as f32).collect();
                let packets = live
                    .accept_samples(&pcm, 16000, i as f64 * 0.020, &mut || 0.0)
                    .unwrap();
                let frame = &packets[0].frame;
                let pitch = Some((frame.timestamp_s, frame.f0_hz));
                (last, _) = session.accept_replay(&pcm, pitch).unwrap();
            }
            last
        }
        let mut session = StreamingSnapshotSession::new(16000).unwrap();
        session.start_calibration();
        replay(&mut session, &synth_vowel_glide(130.0, 175.0, 1.0, 1.2));
        session.finish_calibration().unwrap();

        // When the first pitch arrives at 160 ms, the last 60 ms are silent.
        let mut trial = synth_vowel_glide(230.0, 230.0, 1.1, 0.100);
        trial.resize(2560, 0.0);
        let last = replay(&mut session, &trial);
        let Some(Json::Float(shift)) = last.get("match").and_then(|m| m.get("shift_pct")) else {
            panic!("missing shift for the delayed vowel: {last:?}");
        };
        assert!((shift - 10.0).abs() < 2.5, "expected +10%, got {shift}%");
    }

    #[test]
    fn snapshot_tracks_known_brightness_shift_across_pitch() {
        let cal_sig = synth_vowel_glide(130.0, 175.0, 1.0, 1.2);
        let snap = calibrate_snapshot_buffer(&cal_sig).expect("calibration succeeds");
        assert!(snap.frame_count >= 20);
        assert!(snap.coverage_below_2500_hz > 0.7);

        let query = synth_vowel_glide(230.0, 230.0, 1.10, 0.25);
        let obs = extract_peak_snapped_harmonics(&query, 16000.0, 2000, 230.0).expect("harmonics");
        let matched = match_harmonics(&obs, &snap);
        let shift = matched.shift_pct.expect("valid shift");
        assert!(
            (shift - 10.0).abs() < 2.5,
            "expected ~+10% shift at 230 Hz, got {shift}%"
        );
    }
}
