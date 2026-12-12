use super::PitchGrid;

impl PitchGrid {
    /// One Viterbi DP step: returns `(next_scores, backpointers)`.
    pub(crate) fn viterbi_step(&self, prev: &[f64], emissions: &[f64]) -> (Vec<f64>, Vec<u16>) {
        let n_states = self.n_states();
        let n_voiced = n_states - 1;
        let mut next = vec![f64::NEG_INFINITY; n_states];
        let mut back = vec![0u16; n_states];

        // Find best previous voiced state once for unvoiced transition and far-jump fallback.
        let mut best_v_idx = 1usize;
        let mut best_v_score = prev[1];
        for (s, &val) in prev.iter().enumerate().take(n_states).skip(2) {
            if val > best_v_score {
                best_v_score = val;
                best_v_idx = s;
            }
        }

        // State 0 (unvoiced): from U (0 cost) or best V (-switch_cost).
        let u_from_u = prev[0];
        let u_from_v = best_v_score - self.config.voicing_switch_cost;
        if u_from_v > u_from_u {
            next[0] = u_from_v + emissions[0];
            back[0] = best_v_idx as u16;
        } else {
            next[0] = u_from_u + emissions[0];
            back[0] = 0;
        }

        // Voiced states 1..=n_voiced.
        let from_u_base = prev[0] - self.config.voicing_switch_cost;
        let far_base = best_v_score - self.config.far_jump_penalty;
        for j in 0..n_voiced {
            let mut best_score = from_u_base;
            let mut best_prev = 0u16;
            if far_base > best_score {
                best_score = far_base;
                best_prev = best_v_idx as u16;
            }
            let lo = j.saturating_sub(self.max_step_bins);
            let hi = (j + self.max_step_bins).min(n_voiced - 1);
            for (i, &prev_val) in prev[1..].iter().enumerate().take(hi + 1).skip(lo) {
                let d = i.abs_diff(j);
                let cand = prev_val - self.jump_costs[d];
                if cand > best_score {
                    best_score = cand;
                    best_prev = (i + 1) as u16;
                }
            }
            next[j + 1] = best_score + emissions[j + 1];
            back[j + 1] = best_prev;
        }

        // Subtract max score to keep running DP values bounded over hours-long streams.
        let mut max_score = next[0];
        for &v in &next[1..] {
            if v > max_score {
                max_score = v;
            }
        }
        if max_score.is_finite() {
            for v in &mut next {
                *v -= max_score;
            }
        }

        (next, back)
    }
}
