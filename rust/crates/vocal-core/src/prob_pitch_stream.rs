//! Bounded-memory streaming fixed-lag Viterbi pitch smoother over `prob_pitch`.

use crate::InvalidArgument;
use crate::json::Json;
use crate::prob_pitch::high_pass::HighPass;
use crate::prob_pitch::viterbi::Viterbi;
use crate::prob_pitch::{PitchGrid, ProbPitchConfig, ProbPitchFrame};
use std::collections::VecDeque;

#[derive(Debug, Clone)]
struct PendingFrame {
    time_s: f64,
    back: Vec<u16>,
    nacf: Vec<f64>,
}

/// Bounded-memory streaming fixed-lag Viterbi pitch smoother.
///
/// Emits each frame after `lag_frames` subsequent frames have been observed
/// (default 10 frames = 100 ms at 10 ms hop). Call [`Self::flush`] at end-of-stream
/// to emit the remaining buffered tail frames.
#[derive(Debug, Clone)]
pub struct FixedLagPitchSmoother {
    grid: PitchGrid,
    high_pass: HighPass,
    lag_frames: usize,
    pcm_buf: Vec<f64>,
    next_start: u64,
    // With a hop longer than the window, the next frame can start beyond this chunk.
    gap: usize,
    path: Viterbi,
    pending: VecDeque<PendingFrame>,
}

impl FixedLagPitchSmoother {
    /// # Errors
    /// Rejects invalid grid settings and lag lengths that cannot fit the frame history.
    pub fn new(
        sample_rate_hz: u32,
        config: ProbPitchConfig,
        lag_frames: usize,
    ) -> Result<Self, InvalidArgument> {
        let grid = PitchGrid::new(sample_rate_hz, config)?;
        let capacity = lag_frames
            .checked_add(1)
            .ok_or(InvalidArgument("pitch lag exceeds buffer capacity"))?;
        let mut pending = VecDeque::new();
        pending
            .try_reserve_exact(capacity)
            .map_err(|_| InvalidArgument("pitch lag exceeds buffer capacity"))?;
        Ok(Self {
            grid,
            high_pass: HighPass::new(sample_rate_hz),
            lag_frames,
            pcm_buf: Vec::new(),
            next_start: 0,
            gap: 0,
            path: Viterbi::default(),
            pending,
        })
    }

    /// Feed a chunk of mono PCM samples and return any newly finalized pitch frames.
    ///
    /// # Errors
    /// Rejects non-finite samples before filtering. Propagates transform and sample clock errors.
    pub fn push_samples(
        &mut self,
        samples: &[f64],
    ) -> Result<Vec<ProbPitchFrame>, InvalidArgument> {
        if !samples.iter().all(|s| s.is_finite()) {
            return Err(InvalidArgument("samples must be finite"));
        }
        // The high-pass filter sees every sample, including those between disjoint windows.
        self.pcm_buf
            .extend(samples.iter().map(|&x| self.high_pass.filter(x)));
        let rate = f64::from(self.grid.sample_rate_hz());
        let mut emitted = Vec::new();
        let mut start = self.gap;
        let window = self.grid.win_len();
        let hop = self.grid.hop_len();
        while let Some(frame) = self
            .pcm_buf
            .get(start..)
            .and_then(|tail| tail.get(..window))
        {
            let time_s = (self.next_start as f64 + 0.5 * window as f64) / rate;
            let next_start = self
                .next_start
                .checked_add(hop as u64)
                .ok_or(InvalidArgument("pitch clock overflow"))?;
            let (back, nacf) = self.path.advance(&self.grid, frame)?;
            self.pending.push_back(PendingFrame { time_s, back, nacf });
            if self.pending.len() > self.lag_frames {
                let state = self
                    .path
                    .trace(self.pending.iter().rev().map(|row| row.back.as_slice()))
                    .last();
                let (Some(state), Some(oldest)) = (state, self.pending.pop_front()) else {
                    return Err(InvalidArgument("empty pitch history"));
                };
                emitted.push(self.grid.decode_state(oldest.time_s, state, &oldest.nacf));
            }
            self.next_start = next_start;
            // Both the buffer length and the validated hop fit in isize.
            start += hop;
        }
        let used = start.min(self.pcm_buf.len());
        self.pcm_buf.drain(..used);
        self.gap = start - used;
        Ok(emitted)
    }

    /// Emit the remaining buffered frames at the end of a stream.
    pub fn flush(&mut self) -> Vec<ProbPitchFrame> {
        let rows = self.pending.iter().rev();
        let states = self.path.trace(rows.clone().map(|row| row.back.as_slice()));
        let mut out: Vec<_> = rows
            .zip(states)
            .map(|(row, state)| self.grid.decode_state(row.time_s, state, &row.nacf))
            .collect();
        out.reverse();
        self.pending.clear();
        out
    }

    /// Reset all streaming state while keeping the precomputed grid.
    pub fn reset(&mut self) {
        self.high_pass = HighPass::new(self.grid.sample_rate_hz());
        self.pcm_buf.clear();
        self.next_start = 0;
        self.gap = 0;
        self.path = Viterbi::default();
        self.pending.clear();
    }
}

/// Serialize a slice of [`ProbPitchFrame`] values to a compact JSON array.
///
/// # Errors
/// Rejects a non-finite time, frequency or confidence.
pub fn frames_to_json(frames: &[ProbPitchFrame]) -> Result<String, InvalidArgument> {
    let items: Vec<Json> = frames
        .iter()
        .map(|f| {
            Json::Object(vec![
                ("time_s".to_owned(), Json::Float(f.time_s)),
                (
                    "f0_hz".to_owned(),
                    match f.f0_hz {
                        Some(v) => Json::Float(v),
                        None => Json::Null,
                    },
                ),
                ("voiced".to_owned(), Json::Bool(f.voiced)),
                ("confidence".to_owned(), Json::Float(f.confidence)),
            ])
        })
        .collect();
    Json::Array(items)
        .dump(false)
        .map_err(|_| InvalidArgument("prob_pitch frame serialization produced non-finite number"))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::prob_pitch::{DEFAULT_PROB_PITCH_LAG_FRAMES, track_pitch_viterbi};

    #[test]
    fn a_hop_longer_than_the_window_keeps_the_gap_across_chunks() {
        let cfg = ProbPitchConfig {
            hop_s: 0.075,
            ..ProbPitchConfig::default()
        };
        let mut smoother = FixedLagPitchSmoother::new(16000, cfg, 1).unwrap();
        assert!(smoother.push_samples(&[0.0; 800]).unwrap().is_empty());
        assert!(smoother.push_samples(&[0.0; 1199]).unwrap().is_empty());
        let first = smoother.push_samples(&[0.0]).unwrap();
        assert_eq!(first.len(), 1);
        assert_eq!(first[0].time_s, 0.025);
        let last = smoother.flush();
        assert_eq!(last.len(), 1);
        assert_eq!(last[0].time_s, 0.1);
        assert!(smoother.flush().is_empty());
    }

    #[test]
    fn impossible_lag_lengths_fail_before_streaming() {
        for lag in [usize::MAX, usize::MAX - 1] {
            assert!(FixedLagPitchSmoother::new(16000, ProbPitchConfig::default(), lag).is_err());
        }
    }

    #[test]
    fn streaming_smoother_matches_offline_viterbi_on_harmonic_complex() {
        let rate = 16000;
        let mut audio = vec![0.0; 1600];
        for i in 0..8000 {
            let t = (i as f64) / f64::from(rate);
            let s = 0.4 * libm::sin(2.0 * core::f64::consts::PI * 220.0 * t)
                + 0.6 * libm::sin(2.0 * core::f64::consts::PI * 440.0 * t)
                + 0.3 * libm::sin(2.0 * core::f64::consts::PI * 660.0 * t);
            audio.push(s * 0.3);
        }
        audio.extend(vec![0.0; 1600]);

        let cfg = ProbPitchConfig::default();
        let offline = track_pitch_viterbi(audio.clone(), rate, &cfg).expect("valid audio");
        let mut smoother =
            FixedLagPitchSmoother::new(rate, cfg, DEFAULT_PROB_PITCH_LAG_FRAMES).expect("valid");
        let mut streamed = Vec::new();
        for chunk in audio.chunks(320) {
            streamed.extend(smoother.push_samples(chunk).expect("valid chunk"));
        }
        streamed.extend(smoother.flush());

        assert_eq!(offline.len(), streamed.len());
        assert_eq!(offline, streamed);
    }
}
