//! PVQD v4 stores the fitted weights in acoustic units, including the intercepts.
use super::*;

const MODEL: &str = include_str!(
    "../../../../../src/vocal_analyzer/perception/artifacts/pvqd_voice_quality_v4.json"
);

const COVERAGE: f64 = 0.8;
const CRITICAL: [&str; 4] = [
    "hnr_mean_db",
    "voice_cpps_db",
    "voice_jitter_local_percent",
    "voice_shimmer_local_percent",
];

pub(super) fn contract() -> Result<Json> {
    Ok(object([
        ("artifact", parse(MODEL)?),
        ("coverage", Float(COVERAGE)),
        ("critical", Array(CRITICAL.map(text).into())),
        ("snr", Float(LOW_SNR)),
        ("clipping", Float(CLIPPING)),
    ]))
}

pub(super) fn features(a: &Json) -> Json {
    let pitch = a.field("pitch");
    let voice = a.field("voice_quality");
    let formants = a.field("formants");
    let whole = formants.field("whole_recording");
    let per = formants.field("per_vowel");
    let evidence = per.field("evidence");
    let duration = a.field("audio_info").value("duration_seconds");
    let rate = |n| {
        if duration > 0. {
            scalar(n / duration)
        } else {
            Null
        }
    };
    let fields = |row: &Json, keys: &str| {
        keys.split_whitespace()
            .map(|k| scalar(row.value(k)))
            .collect::<Vec<_>>()
    };
    let mut x = if pitch.value("median") > 0. {
        let mut voiced = fields(pitch, "mean median min max std_dev");
        voiced.push(scalar(round(pitch.value("max") - pitch.value("min"), 1)));
        voiced
    } else {
        vec![Null; 6]
    };
    x.extend(fields(pitch, "percentage_voiced std_dev_semitones p5_hz p25_hz p75_hz p95_hz iqr_hz pitch_dynamism_quotient"));
    x.push(scalar(a.field("harmonicity").value("mean_hnr_db")));
    x.push(if voice.flag("raw_h1_h2_suppressed_at_high_f0") {
        Null
    } else {
        scalar(voice.value("raw_h1_h2_db"))
    });
    x.extend(fields(voice, "corrected_h1_h2_db h1_a3_db cpps_db jitter_local_percent shimmer_local_percent alpha_ratio_db hammarberg_index_db spectral_slope_db_per_oct"));
    x.extend(fields(
        whole,
        "f1_median f2_median f3_median f4_median formant_dispersion_hz vtl_cm",
    ));
    x.push(rate(whole.value("num_voiced_frames")));
    x.extend(fields(
        per.field("aggregate"),
        "f1_median f2_median f3_median",
    ));
    x.push(rate(evidence.value("segment_count")));
    x.extend(fields(evidence, "vowel_class_count mean_stability"));
    x.push(scalar(
        voice.value("alpha_ratio_db") - voice.value("hammarberg_index_db"),
    ));
    Array(x)
}

// Error-free addition into a non-overlapping expansion. A lower component can
// break a halfway tie when rounding the expansion back to a single double.
fn precise_sum(terms: impl Iterator<Item = f64>) -> f64 {
    let mut parts = Vec::<f64>::new();
    for mut x in terms {
        let mut next = 0;
        for i in 0..parts.len() {
            let mut y = parts[i];
            if x.abs() < y.abs() {
                std::mem::swap(&mut x, &mut y);
            }
            let s = x + y;
            let error = y - (s - x);
            if error != 0. {
                parts[next] = error;
                next += 1;
            }
            x = s;
        }
        parts.truncate(next);
        parts.push(x);
    }
    let mut high = parts.pop().unwrap_or_default();
    while let Some(x) = parts.pop() {
        let s = high + x;
        let error = x - (s - high);
        high = s;
        if error != 0. {
            let step = 2. * error;
            if parts
                .last()
                .is_some_and(|tail| tail.is_sign_positive() == error.is_sign_positive())
                && (s + step) - s == step
            {
                return s + step;
            }
            break;
        }
    }
    high
}

pub(super) fn status(d: &Json) -> Json {
    let reason = match d.field("status").string() {
        "disabled" => "perception_disabled",
        "invalid" => "perception_artifact_invalid",
        "failed" => "perception_prediction_failed",
        _ => "perception_artifact_missing",
    };
    evidence::unavailable(reason)
}

pub(super) fn score(d: &Json) -> Result<Json> {
    let packaged = parse(MODEL)?;
    let artifact = d.get("artifact").unwrap_or(&packaged);
    let model = artifact.field("model");
    let names = model.field("feature_names");
    if names != packaged.field("model").field("feature_names") {
        return Ok(evidence::unavailable("perception_schema_mismatch"));
    }
    let a = d.field("analysis");
    let versions = a.field("analysis_method_version");
    let pins = artifact.field("method_versions");
    for (key, _) in packaged.field("method_versions").entries() {
        let leaf = key.rsplit('.').next().unwrap_or(key);
        let version = versions.get(key).or_else(|| versions.get(leaf));
        let default = versions.string();
        let found = version.map_or(if default.is_empty() { "1" } else { default }, Json::string);
        if pins.field(key).string() != found {
            return Ok(evidence::unavailable("incompatible_model"));
        }
    }
    let vector = d.get("values").cloned().unwrap_or_else(|| features(a));
    let values = vector.items();
    let mut missing: usize = 0;
    let mut row = vec![];
    let means = model.field("imputation_values").items();
    if values.len() != names.items().len() || means.len() != values.len() {
        return fail("Invalid feature count");
    }
    for ((name, x), mean) in names.items().iter().zip(values).zip(means) {
        if let Ok(value) = finite("feature", Some(x)) {
            row.push(value);
        } else {
            missing += 1;
            if CRITICAL.contains(&name.string()) {
                return Ok(evidence::unavailable("insufficient_features"));
            }
            row.push(finite("mean", Some(mean))?);
        }
    }
    if (row.len() - missing) as f64 / (row.len() as f64) < COVERAGE {
        return Ok(evidence::unavailable("insufficient_features"));
    }
    let audio = a.field("audio_info");
    let clipped = a.field("metric_evidence").entries().iter().any(|(_, e)| {
        e.field("reasons")
            .items()
            .contains(&text("clipping_detected"))
    });
    if audio.value("estimated_snr_db") < LOW_SNR
        || clipped
        || audio.value("duration_seconds") < 1.
        || a.field("pitch").value("percentage_voiced") < 0.2
    {
        return Ok(evidence::unavailable("low_signal_quality"));
    }
    let f = a.field("formants");
    let validated = missing == 0
        && f.field("reduced_order_search_ran") == &Bool(false)
        && f.field("f4_refit_adopted") == &Bool(false);
    let mut out = artifact.select("model_name model_version uncertainty_mae");
    out.push((
        "evidence_status".into(),
        text(if validated {
            "externally_validated"
        } else {
            "experimental"
        }),
    ));
    let weights = model.field("coefficients").items();
    let biases = model.field("intercepts").items();
    for (i, name) in ["severity", "roughness", "breathiness", "strain"]
        .iter()
        .enumerate()
    {
        let bias = finite("intercept", biases.get(i))?;
        let Some(w) = weights.get(i).filter(|w| w.items().len() == row.len()) else {
            return fail("Invalid ridge coefficients");
        };
        let products = row
            .iter()
            .zip(w.items())
            .map(|(x, k)| x * numeric("weight", Some(k)).unwrap_or(f64::NAN));
        let prediction = precise_sum(products.chain([bias]));
        if !prediction.is_finite() {
            return fail("Non-finite prediction");
        }
        out.push((name.to_string(), Float(prediction.clamp(0., 100.))));
    }
    Ok(Object(out))
}
