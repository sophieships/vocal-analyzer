//! Retain spectra for the holds and only enough PCM for the delayed pitch frames.
use super::{Frame, Reading, decision, envelope::Envelope, source::Comparison, timing};
use vocal_core::prob_pitch::{DEFAULT_PROB_PITCH_LAG_FRAMES, ProbPitchConfig, ProbPitchFrame};
use vocal_core::prob_pitch_stream::FixedLagPitchSmoother;

pub(super) struct Hold {
    history: usize,
    rate: usize,
    smoother: FixedLagPitchSmoother,
    envelope: Envelope,
    frames: Vec<Frame>,
    raw: Vec<f64>,
    start: usize,
    even: bool,
}

impl Hold {
    pub(super) fn new(rate: u32, history: usize) -> Self {
        let config = ProbPitchConfig {
            pitch_floor_hz: 75.0,
            pitch_ceiling_hz: 600.0,
            ..ProbPitchConfig::default()
        };
        Self {
            rate: rate as usize,
            history,
            smoother: FixedLagPitchSmoother::new(rate, config, DEFAULT_PROB_PITCH_LAG_FRAMES)
                .unwrap(),
            envelope: Envelope::new(rate, history),
            frames: Vec::new(),
            raw: Vec::new(),
            start: 0,
            even: true,
        }
    }

    fn extend(&mut self, pitches: Vec<ProbPitchFrame>) {
        for frame in pitches {
            // Take the second of each pair of 10 ms pitch frames, including at flush.
            self.even = !self.even;
            if !self.even {
                continue;
            }
            let center = (frame.time_s * self.rate as f64).round_ties_even() as usize;
            let hz = frame.f0_hz.filter(|_| frame.voiced);
            let spectrum = self.envelope.observe(&self.raw, center - self.start, hz);
            self.frames.push(Frame {
                pitch: spectrum.as_ref().and(hz),
                spectrum,
            });
        }
    }

    pub(super) fn push(&mut self, pcm: &[f64]) -> usize {
        assert!(pcm.len() <= self.rate / 50);
        assert!(self.samples() + pcm.len() <= super::MAX_SECONDS * self.rate);
        let pitches = self.smoother.push_samples(pcm).unwrap();
        self.raw.extend_from_slice(pcm);
        self.extend(pitches);
        // 125 ms of lag and at most 25 ms to the left of a frame center.
        if self.raw.len() > self.rate / 4 {
            let expired = self.raw.len() - self.rate / 5;
            self.raw.drain(..expired);
            self.start += expired;
        }
        self.samples()
    }

    fn samples(&self) -> usize {
        self.start + self.raw.len()
    }

    fn flush(&mut self) {
        let tail = self.smoother.flush();
        self.extend(tail);
    }

    pub(super) fn start_second(mut self) -> Trial {
        let live_count = self.frames.len();
        self.flush();
        Trial {
            current: Hold::new(self.rate as u32, self.history),
            reference: Reference {
                samples: self.samples(),
                live_count,
                costs: vec![None; self.frames.len()],
                frames: self.frames,
            },
            comparison: Comparison::new(),
        }
    }
}

struct Reference {
    frames: Vec<Frame>,
    samples: usize,
    live_count: usize,
    // Elapsed-time alignment can change with each new prefix. Reuse a row
    // only while it still pairs with the same second-hold frame.
    costs: Vec<Option<(usize, [f64; 57])>>,
}

pub(super) struct Trial {
    current: Hold,
    reference: Reference,
    comparison: Comparison,
}

impl Trial {
    pub(super) fn push(&mut self, pcm: &[f64]) -> Option<(usize, Reading)> {
        let samples = self.current.push(pcm);
        let step = self.current.rate / 10;
        if samples > self.reference.samples || samples < 6 * step || !samples.is_multiple_of(step) {
            return None;
        }
        let limit = self.current.frames.len().min(self.reference.live_count);
        Some((100 * (samples / step), self.compare(limit)))
    }

    pub(super) fn finish(mut self) -> Reading {
        self.current.flush();
        self.compare(self.reference.frames.len())
    }

    fn compare(&mut self, limit: usize) -> Reading {
        let reference = &mut self.reference;
        let a = &reference.frames[..limit];
        let b = &self.current.frames;
        let pairs = timing::align(a, b);
        let matched = pairs.len();
        // A whole-hold estimate can survive silence in either hold. Only a
        // matched pair at the current deadline provides new evidence.
        let fresh = limit == b.len()
            && pairs
                .last()
                .is_some_and(|&(i, j)| i + 1 == limit && j + 1 == b.len());
        let estimate = if matched == 0 {
            Err("alignment")
        } else {
            let rows: Vec<_> = pairs
                .into_iter()
                .map(|(i, j)| {
                    let slot = &mut reference.costs[i];
                    if let Some((previous, cost)) = slot
                        && *previous == j
                    {
                        return *cost;
                    }
                    let cost = self.comparison.costs(
                        a[i].spectrum.as_ref().unwrap(),
                        b[j].spectrum.as_ref().unwrap(),
                    );
                    *slot = Some((j, cost));
                    cost
                })
                .collect();
            decision::decide(&rows)
        };
        Reading {
            matched,
            fresh,
            estimate,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::Hold;

    fn packet() -> [f64; 320] {
        // A harmonic train with peaks at 600, 1400 and 2600 Hz.
        std::array::from_fn(|i| {
            let phase = std::f64::consts::TAU * (i % 80) as f64 / 80.0;
            (1..=25)
                .map(|k| {
                    let gain = if matches!(k, 3 | 7 | 13) { 0.12 } else { 0.015 };
                    gain * libm::cos(phase * f64::from(k))
                })
                .sum()
        })
    }

    #[test]
    fn early_comparisons_use_only_emitted_pitch_frames_then_include_both_tails() {
        let mut first = Hold::new(16_000, 9);
        for _ in 0..30 {
            first.push(&packet());
        }
        let mut trial = first.start_second();
        for _ in 0..29 {
            assert!(trial.push(&packet()).is_none());
        }
        let (ms, live) = trial.push(&packet()).unwrap();
        assert_eq!((ms, live.matched), (600, 23));
        assert!(live.fresh);
        assert!(live.estimate.unwrap().abs() < 1e-10);
        let finished = trial.finish();
        assert_eq!(finished.matched, 28);
        assert!(finished.estimate.unwrap().abs() < 1e-10);
    }

    #[test]
    fn late_packets_only_contribute_to_the_complete_comparison() {
        let mut first = Hold::new(16_000, 9);
        let voice = packet();
        for _ in 0..30 {
            first.push(&voice);
        }
        let mut trial = first.start_second();
        let deadlines: Vec<_> = (0..90)
            .filter_map(|_| trial.push(&voice).map(|r| r.0))
            .collect();
        assert_eq!(deadlines, [600]);
        assert_eq!(trial.finish().estimate, Err("alignment"));
    }

    #[test]
    fn silence_cannot_confirm_an_earlier_match() {
        for (quiet_a, quiet_b) in [(true, false), (false, true), (true, true)] {
            let mut first = Hold::new(16_000, 9);
            let voice = packet();
            let silence = [0.0; 320];
            for _ in 0..30 {
                first.push(&voice);
            }
            for _ in 0..20 {
                first.push(if quiet_a { &silence } else { &voice });
            }
            let mut trial = first.start_second();
            for _ in 0..30 {
                trial.push(&voice);
            }
            let late = (0..20)
                .filter_map(|_| trial.push(if quiet_b { &silence } else { &voice }))
                .last()
                .unwrap()
                .1;
            assert!(!late.fresh);
            assert!(late.matched >= 15);
        }
    }
}
