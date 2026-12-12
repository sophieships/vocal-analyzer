//! Corridor candidates retain only summary statistics between fits.
use super::*;
use crate::burg::{Frame, Plan};
use std::array::from_fn;

pub(super) const CEILINGS_HZ: [f64; 9] = [
    4500., 4750., 5000., 5250., 5500., 5750., 6000., 6250., 6500.,
];

// Wide ranges retain high voices. Minimum gaps reject tracks that lost a resonance.
const PLAUSIBLE_F1_HZ: std::ops::RangeInclusive<f64> = 150.0..=1200.;
const PLAUSIBLE_F2_HZ: std::ops::RangeInclusive<f64> = 400.0..=4500.;
const PLAUSIBLE_F3_HZ: std::ops::RangeInclusive<f64> = 1400.0..=5500.;
const MIN_F2_F1_GAP_HZ: f64 = 150.;
const MIN_F3_F2_GAP_HZ: f64 = 300.;
// Ordinary ceiling changes can move a steady vowel's formants by up to 25%.
const IDENTITY_TOLERANCE_RATIO: f64 = 1.25;
// A lost resonance can give a smoother track. Weight both log costs against roughness.
const IDENTITY_WEIGHT: f64 = 12.;
const BANDWIDTH_WEIGHT: f64 = 12.;
// Broad surplus poles can occupy real formant slots even on a smooth track.
const BANDWIDTH_LIMIT_HZ: f64 = 600.;
// On Hillenbrand vowels a broad F4 beside a narrow F5 often marks a surplus pole.
// Require either a small F3–F4 gap or an exceptionally broad F4 before refitting.
const F4_RETRY_BANDWIDTH_HZ: f64 = 900.;
const F4_RETRY_MAX_GAP_HZ: f64 = 850.;
const F4_RETRY_WIDE_BANDWIDTH_HZ: f64 = 1100.;

type Sample = [f64; 10];

#[derive(Debug)]
pub struct Score {
    plan: Plan,
    times: Vec<f64>,
    frames: Vec<Frame>,
    first: Option<f64>,
    next: usize,
    samples: Vec<Sample>,
}

impl Score {
    pub fn new(
        total: usize,
        rate: u32,
        ceiling: u32,
        count: usize,
        times: Vec<f64>,
    ) -> Result<Self, InvalidArgument> {
        let plan = Plan::new(total, rate, ceiling, count)?;
        Ok(Self {
            plan,
            times,
            frames: Vec::new(),
            first: None,
            next: 0,
            samples: Vec::new(),
        })
    }
    pub fn input(&self) -> Option<std::ops::Range<usize>> {
        self.plan.input()
    }
    pub fn append(&mut self, x: &[f64]) -> Result<(), InvalidArgument> {
        let base = self.plan.emitted - self.frames.len();
        self.plan.append(x, &mut self.frames)?;
        let Some(frame) = self.frames.first() else {
            return Ok(());
        };
        let first = *self.first.get_or_insert(frame[0]);
        while let Some(&t) = self.times.get(self.next) {
            let p = (t - first) * 100.;
            // Defer interpolation at the right edge until both frames are available.
            if p > (self.plan.emitted - 1) as f64 && self.input().is_some() {
                break;
            }
            let nearest = p.round_ties_even();
            let offset = p - nearest;
            let row = |i: f64| self.frames.get((i - base as f64) as isize as usize);
            if let Some(r) = row(nearest) {
                let neighbor = row(nearest + offset.signum()).unwrap_or(r);
                let defined = |x: f64| if x == 0. { f64::NAN } else { x };
                self.samples.push(from_fn(|k| {
                    let value = defined(r[k + 1]);
                    if offset.abs() <= 1e-9 {
                        return value;
                    }
                    value + offset.abs() * (defined(neighbor[k + 1]) - value)
                }));
            }
            self.next += 1;
        }
        self.frames.drain(..self.frames.len() - 1);
        Ok(())
    }
    pub fn finish(self) -> Vec<f64> {
        score(&self.samples, self.times.len())
    }
}

// Roughness, F1–F3, B1–B3, F4, B4 and B5. Only F4/B4/B5 ignore missing widths.
pub(super) fn score(rows: &[Sample], n: usize) -> Vec<f64> {
    let mut out = vec![0.; 10];
    for i in 0..5 {
        let (v, mut w): (Vec<_>, Vec<_>) = rows
            .iter()
            .filter(|r| !r[i].is_nan())
            .map(|r| (r[i], r[i + 5]))
            .unzip();
        let m = median(&v);
        if i >= 3 {
            if i == 3 {
                out[7] = m;
            }
            w.retain(|v| !v.is_nan());
            out[5 + i] = median(&w);
            continue;
        }
        out[1 + i] = m;
        out[4 + i] = median(&w);
        out[0] += 4. * (n - v.len()) as f64;
        if m > 0. {
            let jumps: Vec<_> = v.windows(2).map(|p| square((p[1] - p[0]) / m)).collect();
            out[0] += sum(&jumps);
        }
    }
    out
}

fn square(x: f64) -> f64 {
    x * x
}

// Order, ceiling, followed by the ten score fields. A failed fit has NaN roughness.
type Fit = [f64; 12];
fn plausible(r: &Fit) -> bool {
    let [a, b, c] = [r[3], r[4], r[5]];
    PLAUSIBLE_F1_HZ.contains(&a)
        && PLAUSIBLE_F2_HZ.contains(&b)
        && PLAUSIBLE_F3_HZ.contains(&c)
        && c <= r[1]
        && b - a >= MIN_F2_F1_GAP_HZ
        && c - b >= MIN_F3_F2_GAP_HZ
}

fn identity(r: &Fit, center: &[f64]) -> f64 {
    IDENTITY_WEIGHT
        * r[3..6]
            .iter()
            .zip(center)
            .map(|(a, b)| {
                square((libm::log(a / b).abs() - libm::log(IDENTITY_TOLERANCE_RATIO)).max(0.))
            })
            .sum::<f64>()
}

#[derive(Clone, Copy)]
struct Rank<'a>(&'a Fit, f64, f64);
impl Rank<'_> {
    fn compare(&self, other: &Self) -> std::cmp::Ordering {
        let cost = |s: &Self| s.0[2] + s.1 + s.2;
        plausible(other.0)
            .cmp(&plausible(self.0))
            .then_with(|| cost(self).total_cmp(&cost(other)))
            .then_with(|| self.0[1].total_cmp(&other.0[1]))
            .then_with(|| other.0[0].total_cmp(&self.0[0]))
    }
}

/// Return the next (order, ceiling) request, or the winner and its diagnostics.
/// Replaying the small score table lets either host drive the search without a session.
pub fn corridor(rows: &[Fit], order: f64) -> Vec<f64> {
    let find = |o, c| rows.iter().find(|r| r[0] == o && r[1] == c);
    let mut ranked = Vec::new();
    let mut retry = false;
    for o in [order, order - 1.] {
        if o != order && !retry {
            break;
        }
        let mut coarse = Vec::new();
        for &c in CEILINGS_HZ.iter().step_by(2) {
            let Some(r) = find(o, c) else {
                return vec![o, c];
            };
            if !r[2].is_nan() {
                coarse.push(r)
            }
        }
        let valid: Vec<_> = coarse.iter().filter(|r| plausible(r)).collect();
        let centers: [f64; 3] = from_fn(|k| {
            let logs: Vec<_> = valid.iter().map(|r| libm::log(r[k + 3])).collect();
            libm::exp(median(&logs))
        });
        let rank = |r| {
            if !plausible(r) {
                return Rank(r, 0., 0.);
            }
            let bw = r[6..9]
                .iter()
                .filter(|w| w.is_finite())
                .map(|w| square(libm::log(w / BANDWIDTH_LIMIT_HZ).max(0.)))
                .sum::<f64>();
            Rank(r, identity(r, &centers), BANDWIDTH_WEIGHT * bw)
        };
        let best = coarse.iter().copied().map(rank).min_by(Rank::compare);
        if o == order {
            retry = best.is_some_and(|s| s.0[6..9].iter().any(|&w| w > BANDWIDTH_LIMIT_HZ));
        }
        ranked.extend(coarse.into_iter().map(rank));
        for &[left, c, right] in CEILINGS_HZ.array_windows::<3>().step_by(2) {
            if best.is_some_and(|s| s.0[1] != left && s.0[1] != right) {
                continue;
            }
            let Some(r) = find(o, c) else {
                return vec![o, c];
            };
            if !r[2].is_nan() {
                ranked.push(rank(r))
            }
        }
    }
    let Some(Rank(r, id, bw)) = ranked.iter().copied().min_by(Rank::compare) else {
        return vec![];
    };
    let mut refit = false;
    if r[0] == 5.
        && plausible(r)
        && r[10] > F4_RETRY_BANDWIDTH_HZ
        && r[11] <= BANDWIDTH_LIMIT_HZ
        && (r[9] - r[5] <= F4_RETRY_MAX_GAP_HZ || r[10] >= F4_RETRY_WIDE_BANDWIDTH_HZ)
    {
        let Some(f) = find(4., r[1]) else {
            return vec![4., r[1]];
        };
        refit = !f[2].is_nan()
            && plausible(f)
            && identity(f, &r[3..6]) == 0.
            && f[9] > r[5]
            && f[10] < r[10];
    }
    let count = ranked.iter().filter(|s| plausible(s.0)).count();
    let mut result = vec![r[0], r[1], r[2], id, bw, count as f64, ranked.len() as f64];
    result.extend([f64::from(retry), f64::from(refit)]);
    result
}

pub fn medians(rows: &[[f64; 4]], ceiling: f64) -> Vec<f64> {
    let mut out = vec![0.; 9];
    for i in 0..4 {
        let mut values = Vec::new();
        for v in rows.iter().map(|r| r[i]).filter(|v| v.is_finite()) {
            if v > ceiling {
                out[8] += 1.;
            } else if v > 0. {
                values.push(v);
            }
        }
        out[i] = median(&values);
        out[i + 4] = values.len() as f64;
    }
    out
}

pub fn dispersion(values: &[f64]) -> Result<f64, InvalidArgument> {
    let (x, y): (Vec<_>, Vec<_>) = values
        .iter()
        .enumerate()
        .filter(|(_, v)| **v > 0.)
        .map(|(i, &v)| (i as f64 + 1., v))
        .unzip();
    if x.len() < 3 {
        return Ok(f64::NAN);
    }
    let d = one(crate::numeric::polyfit_linear(&x, &y)?.0);
    Ok(if d > 0. && d.is_finite() { d } else { f64::NAN })
}
