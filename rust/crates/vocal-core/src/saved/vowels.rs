//! English heuristic nuclei and stability-weighted segment measurements.
use super::*;

pub fn nuclei(
    db: &[f64],
    times: &[f64],
    first: f64,
    hop: f64,
    duration: f64,
    gap: f64,
) -> Vec<f64> {
    let level = |t: f64| {
        let p = (t - first) / hop;
        if db.is_empty() || !(0.0..=(db.len() - 1) as f64).contains(&p) {
            return f64::NAN;
        }
        let i = p as usize;
        match db.get(i..) {
            Some(&[left, right, ..]) => left + (p - i as f64) * (right - left),
            Some(&[last]) => last,
            _ => f64::NAN,
        }
    };
    // Match arange's effective step after rounding the second timestamp.
    let time = |i: usize| libm::fma(i as f64, (first + 0.01) - first, first);
    let n = ((duration - 0.01 - first) / 0.01).ceil() as usize;
    let mut values: Vec<_> = (0..n)
        .map(|i| level(time(i)))
        .take_while(|v| v.is_finite())
        .collect();
    let threshold = mean(&values) + 0.3 * std(&values);
    values.push(f64::NEG_INFINITY);
    let mut last = -1.;
    let mut out = vec![];
    for (i, &[left, peak, right]) in values.array_windows().enumerate() {
        let t = time(i + 1);
        if peak <= threshold || peak < left || peak < right || t - last < 0.05 {
            continue;
        }
        last = t;
        if !near(times, t, gap) {
            continue;
        }
        let expand = |step: f64| {
            let mut edge = t;
            while edge + step > 0.
                && edge + step < duration
                && level(edge + step) >= peak - 6.
                && near(times, edge + step, gap)
            {
                edge += step;
            }
            edge
        };
        let (a, b) = (expand(-0.005), expand(0.005));
        if b - a >= 0.03 {
            out.extend([a, b]);
        }
    }
    out
}

pub fn stable(rows: &[[f64; 3]], ceiling: f64) -> Vec<f64> {
    let valid = |x: f64| x.is_finite() && x > 0. && x <= ceiling;
    let mut cols: [Vec<f64>; 3] = Default::default();
    for &[a, b, c] in rows {
        if valid(a) && valid(b) {
            cols[0].push(a);
            cols[1].push(b);
            if valid(c) {
                cols[2].push(c)
            }
        }
    }
    if cols[0].len() < 3 {
        return vec![];
    }
    let cv = |v: &[f64]| std(v) / mean(v);
    let spread = (cv(&cols[0]) + cv(&cols[1])) / 2.;
    if spread > 0.30 {
        return vec![];
    }
    let mut out = vec![];
    for v in cols {
        let n = v.len();
        let trim = if n < 3 { 0 } else { (n / 5).max(1) };
        let (_, rest) = v.split_at(trim);
        let (middle, _) = rest.split_at(n - 2 * trim);
        out.push(one(median(middle)));
    }
    out.push(round((1. - spread / 0.15).max(0.), 3));
    out
}

/// Segment rows are F1, F2, optional F3, stability, duration.
pub fn aggregate(rows: &[[f64; 5]]) -> Vec<f64> {
    let weight = |r: &[f64; 5]| (r[3] * r[4]).max(0.);
    let weighted = rows.iter().any(|r| weight(r) > 0.);
    let mut out = vec![
        f64::from(weighted),
        mean(&rows.iter().map(|r| r[3]).collect::<Vec<_>>()),
    ];
    let mut add_column = |column: fn(&[f64; 5]) -> f64| {
        let mut values = Vec::new();
        let mut total = 0.;
        let mut mass = 0.;
        for r in rows {
            let value = column(r);
            if value.is_finite() {
                values.push(value);
                total += value * weight(r);
                mass += weight(r);
            }
        }
        let m = median(&values);
        out.extend([
            one(if weighted { total / mass } else { m }),
            one(m),
            one(std(&values)),
        ]);
    };
    add_column(|r| r[0]);
    add_column(|r| r[1]);
    add_column(|r| r[2]);
    out
}

/// Sorted segment rows: start, end, duration, F1–F3, stability and class index.
pub fn merge(rows: &[[f64; 8]]) -> Vec<f64> {
    let mut merged: Vec<[f64; 8]> = Vec::new();
    for r in rows {
        if let Some(prev) = merged.last_mut()
            && r[0] <= prev[1] + 0.01
            && r[7] == prev[7]
        {
            let added = (r[1] - prev[1].max(r[0])).max(0.);
            prev[2] = round(prev[2] + added, 4);
            prev[1] = prev[1].max(r[1]);
            if r[6] >= prev[6] {
                [prev[3], prev[4], prev[5], prev[6]] = [r[3], r[4], r[5], r[6]];
            }
        } else {
            merged.push(*r);
        }
    }
    merged.into_flattened()
}

pub fn classify(centers: &[[f64; 2]], a: f64, b: f64) -> f64 {
    let distance = |[x, y]: [f64; 2]| {
        let u = (a - x) / 650.;
        let v = (b - y) / 2000.;
        u * u + v * v
    };
    centers
        .iter()
        .copied()
        .map(distance)
        .enumerate()
        .min_by(|x, y| x.1.total_cmp(&y.1))
        .map_or(f64::NAN, |(i, _)| i as f64)
}
