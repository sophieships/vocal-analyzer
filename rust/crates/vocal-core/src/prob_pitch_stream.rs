//! Bounded-memory streaming fixed-lag Viterbi pitch smoother over `prob_pitch`.

use crate::InvalidArgument;
use crate::json::Json;
use crate::prob_pitch::high_pass::HighPass;
use crate::prob_pitch::{PitchGrid, ProbPitchConfig, ProbPitchFrame};

/// Bounded-memory streaming fixed-lag Viterbi pitch smoother.
///
/// Emits each frame after `lag_frames` subsequent frames have been observed
/// (default 10 frames = 100 ms at 10 ms hop). Call [`flush`] at end-of-stream
/// to emit the remaining buffered tail frames.
#[derive(Debug, Clone)]
pub struct FixedLagPitchSmoother {
    grid: PitchGrid,
    high_pass: HighPass,
    lag_frames: usize,
    pcm_buf: Vec<f64>,
    samples_consumed: u64,
    dp: Vec<f64>,
    has_started: bool,
    ring_back: Vec<Vec<u16>>,
    ring_nacf: Vec<Vec<f64>>,
    ring_time: Vec<f64>,
    ring_len: usize,
    ring_head: usize,
}

impl FixedLagPitchSmoother {
    pub fn new(
        sample_rate_hz: u32,
        config: ProbPitchConfig,
        lag_frames: usize,
    ) -> Result<Self, InvalidArgument> {
        let grid = PitchGrid::new(sample_rate_hz, config)?;
        let cap = lag_frames + 1;
        Ok(Self {
            grid,
            high_pass: HighPass::new(sample_rate_hz),
            lag_frames,
            pcm_buf: Vec::new(),
            samples_consumed: 0,
            dp: Vec::new(),
            has_started: false,
            ring_back: vec![Vec::new(); cap],
            ring_nacf: vec![Vec::new(); cap],
            ring_time: vec![0.0; cap],
            ring_len: 0,
            ring_head: 0,
        })
    }

    /// Feed a chunk of mono PCM samples and return any newly finalized pitch frames.
    pub fn push_samples(
        &mut self,
        samples: &[f64],
    ) -> Result<Vec<ProbPitchFrame>, InvalidArgument> {
        if !samples.iter().all(|s| s.is_finite()) {
            return Err(InvalidArgument("samples must be finite"));
        }
        self.pcm_buf
            .extend(samples.iter().map(|&x| self.high_pass.filter(x)));
        let rate = f64::from(self.grid.sample_rate_hz());
        let cap = self.lag_frames + 1;
        let mut emitted = Vec::new();

        while self.pcm_buf.len() >= self.grid.win_len() {
            let time_s =
                ((self.samples_consumed as f64) + 0.5 * (self.grid.win_len() as f64)) / rate;
            let (emissions, nacf) = self
                .grid
                .observe_frame(&self.pcm_buf[..self.grid.win_len()]);
            let back = if !self.has_started {
                self.dp = emissions;
                self.has_started = true;
                vec![0u16; self.grid.n_states()]
            } else {
                let (next, bp) = self.grid.viterbi_step(&self.dp, &emissions);
                self.dp = next;
                bp
            };

            let slot = (self.ring_head + self.ring_len) % cap;
            self.ring_back[slot] = back;
            self.ring_nacf[slot] = nacf;
            self.ring_time[slot] = time_s;
            if self.ring_len < cap {
                self.ring_len += 1;
            } else {
                self.ring_head = (self.ring_head + 1) % cap;
            }

            if self.ring_len == cap {
                let mut state = 0usize;
                for (s, &val) in self.dp.iter().enumerate().skip(1) {
                    if val > self.dp[state] {
                        state = s;
                    }
                }
                for step in (1..cap).rev() {
                    let idx = (self.ring_head + step) % cap;
                    state = self.ring_back[idx][state] as usize;
                }
                let oldest = self.ring_head;
                emitted.push(self.grid.decode_state(
                    self.ring_time[oldest],
                    state,
                    &self.ring_nacf[oldest],
                ));
                self.ring_head = (self.ring_head + 1) % cap;
                self.ring_len -= 1;
            }

            self.pcm_buf.drain(..self.grid.hop_len());
            self.samples_consumed += self.grid.hop_len() as u64;
        }

        Ok(emitted)
    }

    /// Emit the remaining buffered frames at the end of a stream.
    pub fn flush(&mut self) -> Vec<ProbPitchFrame> {
        if self.ring_len == 0 {
            return Vec::new();
        }
        let cap = self.lag_frames + 1;
        let mut best_last = 0usize;
        for (s, &val) in self.dp.iter().enumerate().skip(1) {
            if val > self.dp[best_last] {
                best_last = s;
            }
        }
        let mut states = vec![0usize; self.ring_len];
        states[self.ring_len - 1] = best_last;
        for step in (1..self.ring_len).rev() {
            let idx = (self.ring_head + step) % cap;
            states[step - 1] = self.ring_back[idx][states[step]] as usize;
        }
        let mut out = Vec::with_capacity(self.ring_len);
        for (offset, &st) in states.iter().enumerate() {
            let idx = (self.ring_head + offset) % cap;
            out.push(
                self.grid
                    .decode_state(self.ring_time[idx], st, &self.ring_nacf[idx]),
            );
        }
        self.ring_len = 0;
        self.ring_head = 0;
        out
    }

    /// Reset all streaming state while keeping the precomputed grid.
    pub fn reset(&mut self) {
        self.high_pass = HighPass::new(self.grid.sample_rate_hz());
        self.pcm_buf.clear();
        self.samples_consumed = 0;
        self.dp.clear();
        self.has_started = false;
        self.ring_len = 0;
        self.ring_head = 0;
    }
}

/// Serialize a slice of [`ProbPitchFrame`] values to a compact JSON array.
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
