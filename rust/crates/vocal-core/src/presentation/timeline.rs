//! The stored 0.1 ms grid can alternate between 6.2 and 6.3 ms and have gaps.
//! Count the nearest whole number of frames per gap, then divide the entire span.
use super::{Json, numeric, object, text};
use crate::{numeric::median, rounding::python_round};

fn result(series: Vec<Json>, support: f64, value: Option<f64>, reason: Option<&str>) -> Json {
    object([
        ("row_estimator", text("timeline_burg_f1_f3_v1")),
        ("series", Json::Array(series)),
        (
            "summary",
            object([
                ("estimator", text("timeline_burg_f1_f3_median_v1")),
                ("value_hz", value.map_or(Json::Null, Json::Float)),
                ("support_s", Json::Float(support)),
                ("unavailable_reason", reason.map_or(Json::Null, text)),
            ]),
        ),
    ])
}

pub(super) fn resonance(tracks: &Json) -> Json {
    if tracks == &Json::Null || matches!(tracks,Json::Array(rows) if rows.is_empty()) {
        return result(vec![], 0., None, Some("no_tracks"));
    }
    let malformed = || result(vec![], 0., None, Some("malformed_tracks"));
    let Json::Array(rows) = tracks else {
        return malformed();
    };
    let mut times = Vec::with_capacity(rows.len());
    let mut series = Vec::with_capacity(rows.len());
    let mut values = Vec::new();
    for row in rows {
        let [time, f1, f2, f3] = row.items() else {
            return malformed();
        };
        let Ok(t) = numeric("time", Some(time)) else {
            return malformed();
        };
        if !t.is_finite() || times.last().is_some_and(|previous| t <= *previous) {
            return malformed();
        }
        times.push(t);
        let [Ok(a), Ok(b), Ok(c)] = [f1, f2, f3].map(|v| {
            if v == &Json::Null {
                Ok(f64::NAN)
            } else {
                numeric("formant", Some(v))
            }
        }) else {
            return malformed();
        };
        let value = if 0. < a && a < b && b < c && c.is_finite() {
            let hz = (c - a) / 2.;
            values.push(hz);
            Json::Float(hz)
        } else {
            Json::Null
        };
        series.push(Json::Array(vec![time.clone(), value]));
    }
    let support = if times.len() < 2 {
        0.
    } else {
        let gaps: Vec<_> = times.windows(2).map(|pair| pair[1] - pair[0]).collect();
        let typical = median(&gaps);
        let frames: f64 = gaps
            .iter()
            .map(|gap| (gap / typical).round_ties_even().max(1.))
            .sum();
        let step = (times[times.len() - 1] - times[0]) / frames;
        python_round(values.len() as f64 * step, 3)
    };
    if support < 0.5 {
        result(series, support, None, Some("short_support"))
    } else {
        result(series, support, Some(median(&values)), None)
    }
}
