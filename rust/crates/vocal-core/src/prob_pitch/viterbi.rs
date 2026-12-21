use super::{PitchGrid, ProbPitchFrame};
use crate::InvalidArgument;

/// One score per state, starting with unvoiced. No transition precedes the first frame.
#[derive(Debug, Clone, Default)]
pub(crate) struct Viterbi {
    scores: Option<Vec<f64>>,
}

// Strict comparison keeps the first state on a tie, including unvoiced.
fn best(scores: &[f64]) -> (usize, f64) {
    let Some((&first, rest)) = scores.split_first() else {
        unreachable!("a pitch grid always has at least one voiced bin");
    };
    rest.iter()
        .enumerate()
        .fold((0, first), |winner, (i, &score)| {
            if score > winner.1 {
                (i + 1, score)
            } else {
                winner
            }
        })
}

impl Viterbi {
    pub(crate) fn advance(
        &mut self,
        grid: &PitchGrid,
        frame: &[f64],
    ) -> Result<(Vec<u16>, Vec<f64>), InvalidArgument> {
        let (mut scores, nacf) = grid.observe_frame(frame)?;
        let mut back = vec![0; scores.len()];
        if let Some(prev) = &self.scores {
            grid.transition(prev, &mut scores, &mut back)?;
        }
        self.scores = Some(scores);
        Ok((back, nacf))
    }

    /// Rows and decoded states both run from the newest frame to the oldest.
    pub(crate) fn trace<'a>(
        &self,
        rows: impl Iterator<Item = &'a [u16]>,
    ) -> impl Iterator<Item = usize> {
        let mut state = self.scores.as_deref().map_or(0, |scores| best(scores).0);
        rows.map(move |back| {
            let current = state;
            let Some(&previous) = back.get(current) else {
                unreachable!("all backpointers and scores belong to the same pitch grid");
            };
            state = usize::from(previous);
            current
        })
    }
}

impl PitchGrid {
    fn transition(
        &self,
        prev: &[f64],
        next: &mut [f64],
        back: &mut [u16],
    ) -> Result<(), InvalidArgument> {
        if next.len() != prev.len() || next.len() != back.len() {
            return Err(InvalidArgument("pitch state dimensions differ"));
        }
        let ([unvoiced, voiced @ ..], [next_u, next_v @ ..], [back_u, back_v @ ..]) =
            (prev, &mut *next, back)
        else {
            return Err(InvalidArgument("empty pitch state row"));
        };
        let (best_bin, best_score) = best(voiced);
        let best_voiced = (best_bin + 1) as u16;
        let from_voiced = best_score - self.config.voicing_switch_cost;
        if from_voiced > *unvoiced {
            *next_u += from_voiced;
            *back_u = best_voiced;
        } else {
            *next_u += unvoiced;
        }

        let from_u = unvoiced - self.config.voicing_switch_cost;
        let far = best_score - self.config.far_jump_penalty;
        for (j, (score, predecessor)) in next_v.iter_mut().zip(back_v).enumerate() {
            let (mut winner, mut state) = if far > from_u {
                (far, best_voiced)
            } else {
                (from_u, 0)
            };
            // Align the symmetric penalty table with the allowed bins in ascending order.
            let lo = j.saturating_sub(self.max_step_bins);
            let end = (j + self.max_step_bins + 1).min(voiced.len());
            let start = self.max_step_bins + lo - j;
            let (Some(candidates), Some(costs)) = (
                voiced.get(lo..end),
                self.jump_costs.get(start..start + (end - lo)),
            ) else {
                return Err(InvalidArgument("invalid pitch transition window"));
            };
            for (offset, (&prior, &cost)) in candidates.iter().zip(costs).enumerate() {
                let candidate = prior - cost;
                if candidate > winner {
                    winner = candidate;
                    state = (lo + offset + 1) as u16;
                }
            }
            *score += winner;
            *predecessor = state;
        }

        // Keep running scores bounded over hours-long streams.
        let (_, max_score) = best(next);
        if max_score.is_finite() {
            for score in next {
                *score -= max_score;
            }
        }
        Ok(())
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
        let Some(bin) = self.bins.get(state - 1) else {
            unreachable!("each voiced state names one pitch bin");
        };
        let center = (libm::round(bin.lag) as usize).clamp(1, self.win_len - 2);
        let lo = center.saturating_sub(2).max(1);
        let hi = (center + 2).min(self.win_len - 2);
        let Some(region) = nacf.get(lo - 1..=hi + 1) else {
            unreachable!("every observed frame has a full autocorrelation window");
        };
        // Start at the nominal lag so an equal neighboring peak never moves it.
        let Some(initial) = region.array_windows::<3>().nth(center - lo) else {
            unreachable!("the search region includes the nominal lag");
        };
        let mut best_lag = center;
        let mut peak = initial;
        for (offset, candidate) in region.array_windows::<3>().enumerate() {
            if candidate[1] > peak[1] {
                best_lag = lo + offset;
                peak = candidate;
            }
        }
        let &[before, at, after] = peak;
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
}
