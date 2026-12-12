//! Decisions around the batch estimators. Each kernel releases its scratch before the next.
use super::*;
use crate::numeric::{mean, median, std};

fn bandwidth(power: &[f64], nyquist: f64, duration: f64) -> Json {
    if nyquist <= 4000. {
        return Float(nyquist);
    }
    if nyquist < 7000. || power.len() < 70 || !power[20..70].iter().all(|x| x.is_finite()) {
        return Null;
    }
    // Match the level-to-energy conversion before averaging over the LTAS bins.
    let levels: Vec<_> = power[..70]
        .iter()
        .map(|p| 10. * libm::log10(p.max(4e-38)))
        .collect();
    let energy: Vec<_> = levels.iter().map(|db| libm::pow(10., db / 10.)).collect();
    let level = |lo: usize, hi: usize| 10. * libm::log10(mean(&energy[lo..hi]));
    let reference = level(20, 32);
    let shoulder = level(32, 40);
    let ceiling = Float(nyquist.min(8000.));
    if level(40, 46) > reference.max(shoulder) - 6. {
        return ceiling;
    }
    let floor = level(56, 70);
    let (drop, edge) = (reference - floor, shoulder - floor);
    // Smooth high-frequency noise can mask the sharp drop of a low-pass channel.
    let tail = &levels[56..70];
    let diff: Vec<_> = tail.windows(2).map(|w| w[1] - w[0]).collect();
    let smooth = std(tail).min(std(&diff)) < 0.2_f64.max(0.65 / libm::sqrt(duration));
    if (drop >= 40. && edge >= 20.) || (smooth && drop >= 8. && level(46, 54) - floor < edge / 3.) {
        return (22..=40)
            .rev()
            .step_by(2)
            .find(|&hi| level(hi - 2, hi) >= reference - 6.)
            .map_or(Null, |hi| Float(((hi - 1) * 100) as f64));
    }
    ceiling
}

fn harmonics(d: &Json, samples: &[f64]) -> Json {
    let medians = |key| {
        d.field(key)
            .items()
            .iter()
            .map(|column| {
                let values: Vec<_> = column
                    .items()
                    .iter()
                    .filter_map(|x| finite("pole", Some(x)).ok().filter(|v| *v > 0.))
                    .collect();
                round(median(&values), 1)
            })
            .collect::<Vec<_>>()
    };
    let h = crate::harmonics::harmonics(
        samples,
        d.value("rate"),
        d.value("pitch"),
        &medians("formants"),
        &medians("bandwidths"),
    );
    let preferred = if h.h1_a3_db.is_some() {
        text("h1_a3")
    } else if h.corrected_h1_h2_db.is_some() {
        text("corrected_h1_h2")
    } else if h.raw_h1_h2_db.is_none() {
        return Null;
    } else if h.raw_h1_h2_suppressed_at_high_f0 {
        Null
    } else {
        text("raw_h1_h2")
    };
    object([
        ("raw_h1_h2_db", h.raw_h1_h2_db.map_or(Null, Float)),
        (
            "corrected_h1_h2_db",
            h.corrected_h1_h2_db.map_or(Null, Float),
        ),
        ("h1_a3_db", h.h1_a3_db.map_or(Null, Float)),
        ("preferred_metric", preferred),
        (
            "raw_h1_h2_suppressed_at_high_f0",
            Bool(h.raw_h1_h2_suppressed_at_high_f0),
        ),
    ])
}

pub(super) fn measure(action: &str, d: &Json, samples: &[f64]) -> Result<Json> {
    let pitch = d.value("pitch");
    let rate = d.value("rate");
    if matches!(action, "intensity" | "harmonics" | "bandwidth")
        && !(1.0..=u32::MAX as f64).contains(&rate)
    {
        return fail("Invalid sample rate");
    }
    Ok(match action {
        "skip" if !pitch.is_finite() || pitch <= 0. => text("harmonics_invalid_pitch"),
        "skip" if 2. * pitch >= rate / 2. => text("harmonics_above_nyquist"),
        "skip" => Null,
        "harmonics" => harmonics(d, samples),
        "intensity" => crate::intensity::measure(samples, rate as u32, d.value("floor"), false)
            .mean_db
            .map_or(Null, Float),
        "bandwidth" => bandwidth(samples, rate / 2., d.value("duration")),
        "complements" => {
            let mut quality = d.field("harmonic").entries().to_vec();
            for key in ["cpps", "ltas", "perturbation"] {
                for (name, value) in d.field(key).entries() {
                    if name != "effective_bandwidth_hz" && *value != Null {
                        quality.retain(|(k, _)| k != name);
                        quality.push((name.clone(), value.clone()));
                    }
                }
            }
            if quality.is_empty() && d.field("harmonic") == &Null {
                Null
            } else {
                Object(quality)
            }
        }
        "coherence" => {
            let tilt = d.number("corrected").or_else(|| {
                if d.flag("suppressed") {
                    None
                } else {
                    d.number("raw")
                }
            });
            let Some(tilt) = tilt else { return Ok(Null) };
            let score = 1. - (pitch - tilt).abs();
            let class = if score >= 0.7 {
                "matched"
            } else if score <= 0.3 {
                "divergent"
            } else {
                "neutral"
            };
            object([("score", Float(score)), ("classification", text(class))])
        }
        "sibilants" => match d.field("method").string() {
            _ if rate < 16000. => Null,
            "energy" => text("energy"),
            "word_gated" if d.flag("phones") => text("phone_gated"),
            "word_gated" if d.flag("transcript") => text("word_gated"),
            "word_gated" => text("transcript_unavailable"),
            _ => Null,
        },
        "candidate" => {
            let s: String = d
                .field("label")
                .string()
                .to_lowercase()
                .chars()
                .filter(|c| c.is_alphabetic())
                .collect();
            Bool(if d.flag("phone") {
                matches!(s.as_str(), "s" | "z")
            } else {
                s.contains(['s', 'z']) && !s.contains("sh")
            })
        }
        "scale_skip" if rate < 16000. => text("sample_rate_below_16khz"),
        "scale_skip" => Null,
        "scale_grid" => Bool((d.value("hop") - 0.01).abs() <= 1.1e-7),
        _ => return fail("Unknown saved analysis action"),
    })
}
