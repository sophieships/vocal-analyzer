//! Streaming session wrapper around `crate::resonance_snapshot` for real-time mic capture.

use crate::InvalidArgument;
use crate::json::{Json, object};
use crate::pitch::{PitchOptions, estimate_f0};
use crate::resampling::{DEFAULT_NUM_TAPS, RESONANCE_ANALYSIS_RATE_HZ, StreamingDecimator};
use crate::resonance_snapshot::{
    PersonalSnapshot, SNAPSHOT_HOP_S, SnapshotCalibrator, SnapshotMatch,
    extract_peak_snapped_harmonics, match_harmonics,
};
use crate::ring_buffer::{FrameScheduler, MonoRingBuffer};

const SNAPSHOT_MIN_CONFIDENCE: f64 = 0.35;
const SNAPSHOT_MIN_RMS: f64 = 1e-4;
const ANALYSIS_WINDOW_S: f64 = 0.050;
const FULL_WINDOW_SAMPLES: usize = 800;
const BUFFER_DURATION_S: f64 = 0.250;
/// Cap each ring append below `BUFFER_DURATION_S` so large PCM buffers never lose frames.
const MAX_CHUNK_SAMPLES: usize = 1_600;

/// Calibrate a [`PersonalSnapshot`] directly from a 16 kHz mono buffer.
pub fn calibrate_snapshot_buffer(samples_16k: &[f64]) -> Result<PersonalSnapshot, &'static str> {
    let rate = RESONANCE_ANALYSIS_RATE_HZ;
    let frame_len = 640usize;
    let hop = 320usize;
    let opts = PitchOptions {
        min_confidence: SNAPSHOT_MIN_CONFIDENCE,
        min_rms: SNAPSHOT_MIN_RMS,
        ..PitchOptions::default()
    };
    let mut cal = SnapshotCalibrator::new();
    let mut start = 0usize;
    while start + frame_len <= samples_16k.len() {
        let slice = &samples_16k[start..start + frame_len];
        if let Ok(pitch) = estimate_f0(slice, rate, &opts)
            && pitch.voiced
            && pitch.confidence >= SNAPSHOT_MIN_CONFIDENCE
            && let Some(f0) = pitch.f0_hz
            && let Some(obs) = extract_peak_snapped_harmonics(
                samples_16k,
                f64::from(rate),
                start + frame_len / 2,
                f0,
            )
        {
            cal.add_harmonics(&obs);
        }
        start += hop;
    }
    cal.finish()
}

/// Stateful streaming session that decimates mic PCM to 16 kHz, calibrates a personal vowel
/// snapshot on demand, and returns real-time brightness shift estimates (`shift_pct`).
#[derive(Debug)]
pub struct StreamingSnapshotSession {
    decimator: StreamingDecimator,
    rate_16k: u32,
    buffer: MonoRingBuffer,
    scheduler: FrameScheduler,
    samples_seen: u64,
    calibrating: Option<SnapshotCalibrator>,
    snapshot: Option<PersonalSnapshot>,
}

impl StreamingSnapshotSession {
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
            samples_seen: 0,
            calibrating: None,
            snapshot: None,
        })
    }

    pub fn start_calibration(&mut self) {
        self.calibrating = Some(SnapshotCalibrator::new());
    }

    pub fn finish_calibration(&mut self) -> Result<Json, &'static str> {
        let Some(cal) = self.calibrating.take() else {
            return Err("not_calibrating");
        };
        let snap = cal.finish()?;
        let summary = snap.summary_wire();
        self.snapshot = Some(snap);
        Ok(summary)
    }

    pub fn clear_snapshot(&mut self) {
        self.calibrating = None;
        self.snapshot = None;
    }

    pub fn has_snapshot(&self) -> bool {
        self.snapshot.is_some()
    }

    /// Feed a chunk of mono float32 PCM at `source_rate_hz`; returns the latest frame match JSON
    /// (or calibration progress while calibrating).
    pub fn accept_samples(&mut self, samples: &[f32]) -> Result<Json, InvalidArgument> {
        if !samples.iter().all(|s| s.is_finite()) {
            return Err(InvalidArgument("samples must be finite"));
        }
        let widened_in: Vec<f64> = samples.iter().map(|&s| f64::from(s)).collect();
        let decimated = self.decimator.process(&widened_in);
        if !decimated.is_empty() {
            let hop = self.scheduler.hop_samples();
            let rate = f64::from(self.rate_16k);
            let opts = PitchOptions {
                min_confidence: SNAPSHOT_MIN_CONFIDENCE,
                min_rms: SNAPSHOT_MIN_RMS,
                ..PitchOptions::default()
            };

            let mut latest_match: Option<SnapshotMatch> = None;
            for chunk in decimated.chunks(MAX_CHUNK_SAMPLES) {
                let timestamp_s = self.samples_seen as f64 / rate;
                self.samples_seen += chunk.len() as u64;
                self.buffer.append(chunk, timestamp_s)?;
                let positions = self.scheduler.accept(chunk.len() as u64, timestamp_s)?;
                for pos in positions {
                    let end_sample =
                        (pos.sample_index + hop).min(self.buffer.total_samples_written());
                    let raw = self
                        .buffer
                        .window_ending_at(end_sample, ANALYSIS_WINDOW_S)?;
                    if raw.len() < FULL_WINDOW_SAMPLES {
                        continue;
                    }
                    let win: Vec<f64> = raw.into_iter().map(f64::from).collect();
                    let pitch = estimate_f0(&win, self.rate_16k, &opts)?;
                    if !pitch.voiced || pitch.confidence < SNAPSHOT_MIN_CONFIDENCE {
                        latest_match = Some(SnapshotMatch::withheld("unvoiced", 0, 0));
                        continue;
                    }
                    let Some(f0) = pitch.f0_hz else {
                        latest_match = Some(SnapshotMatch::withheld("unvoiced", 0, 0));
                        continue;
                    };
                    let Some(obs) = extract_peak_snapped_harmonics(&win, rate, win.len() / 2, f0)
                    else {
                        latest_match = Some(SnapshotMatch::withheld("too_few_harmonics", 0, 0));
                        continue;
                    };
                    if let Some(cal) = self.calibrating.as_mut() {
                        cal.add_harmonics(&obs);
                    } else if let Some(snap) = self.snapshot.as_ref() {
                        latest_match = Some(match_harmonics(&obs, snap));
                    }
                }
            }

            if let Some(cal) = self.calibrating.as_ref() {
                return Ok(object([
                    ("mode", Json::Str("calibrating".to_owned())),
                    ("calibration_frames", Json::Int(cal.frame_count() as i64)),
                    ("match", Json::Null),
                ]));
            }
            if self.snapshot.is_some() {
                return Ok(object([
                    ("mode", Json::Str("tracking".to_owned())),
                    ("calibration_frames", Json::Int(0)),
                    ("match", latest_match.map_or(Json::Null, |m| m.to_wire())),
                ]));
            }
        }
        Ok(object([
            (
                "mode",
                Json::Str(
                    if self.calibrating.is_some() {
                        "calibrating"
                    } else if self.snapshot.is_some() {
                        "tracking"
                    } else {
                        "idle"
                    }
                    .to_owned(),
                ),
            ),
            (
                "calibration_frames",
                Json::Int(
                    self.calibrating
                        .as_ref()
                        .map_or(0, |c| c.frame_count() as i64),
                ),
            ),
            ("match", Json::Null),
        ]))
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
