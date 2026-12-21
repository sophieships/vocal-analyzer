//! Saved measurements enter here without audio, waveform, transcript or provenance.
//! The hosts supply the display catalog and an already resolved goal profile.
mod metrics;
mod summary;
mod timeline;

use crate::exercise_parsing::{Result, fail, numeric};
use crate::goal_profiles::{Band, target_state, text};
use crate::json::{Json, object, parse};

impl Json {
    pub(crate) fn field(&self, key: &str) -> &Self {
        self.get(key).unwrap_or(&Self::Null)
    }

    pub(crate) fn number(&self, key: &str) -> Option<f64> {
        numeric(key, self.get(key)).ok().filter(|n| n.is_finite())
    }

    pub(crate) fn string(&self) -> &str {
        if let Self::Str(s) = self { s } else { "" }
    }

    pub(crate) fn items(&self) -> &[Self] {
        let Self::Array(items) = self else { return &[] };
        items
    }

    fn or_text(&self, key: &str, default: &str) -> Self {
        self.get(key).cloned().unwrap_or_else(|| text(default))
    }

    pub(crate) fn select(&self, keys: &str) -> Vec<(String, Self)> {
        keys.split_whitespace()
            .filter_map(|k| Some((k.to_string(), self.get(k)?.clone())))
            .collect()
    }
}

struct Reading<'a> {
    analysis: &'a Json,
    profile: &'a Json,
    catalog: &'a Json,
    pitch: &'a Json,
    median: f64,
    whole: &'a Json,
    per: &'a Json,
    quality: &'a Json,
    high_f0: f64,
    duration: f64,
    rate: f64,
}

impl<'a> Reading<'a> {
    fn new(data: &'a Json) -> Result<Self> {
        let analysis = data.field("analysis");
        let pitch = analysis.field("pitch");
        let audio = analysis.field("audio_info");
        let catalog = data.field("catalog");
        Ok(Self {
            analysis,
            profile: data.field("profile"),
            catalog,
            pitch,
            median: numeric("median", pitch.get("median"))?,
            whole: analysis.field("whole_recording"),
            per: analysis.field("per_vowel"),
            quality: analysis.field("voice_quality"),
            high_f0: numeric("high_f0", catalog.get("high_f0"))?,
            duration: numeric("duration_seconds", audio.get("duration_seconds"))?,
            rate: numeric("sample_rate", audio.get("sample_rate"))?,
        })
    }

    fn classify(&self, key: &str, value: f64) -> Result<&'static str> {
        let metrics = self.profile.field("classify_metrics").items();
        if !metrics.contains(&text(key)) {
            return Ok("");
        }
        let range = self.catalog.field("ranges").field(key);
        Ok(if value < numeric("low", range.get("low"))? {
            "masculine"
        } else if value < numeric("high", range.get("high"))? {
            "androgynous"
        } else {
            "feminine"
        })
    }

    fn target(&self, key: &str, value: f64) -> Json {
        let range = self.profile.field("target_bands").field(key);
        let band = range
            .number("low")
            .zip(range.number("high"))
            .map(|(low, high)| Band { low, high });
        target_state(band, Some(value)).map_or(Json::Null, text)
    }

    fn evidence(&self, key: &str) -> &Json {
        self.analysis.field("metric_evidence").field(key)
    }

    fn reasons(&self, evidence: &Json) -> String {
        evidence
            .field("reasons")
            .items()
            .iter()
            .map(|reason| {
                let name = reason.string();
                self.catalog
                    .field("reasons")
                    .get(name)
                    .map_or_else(|| name.replace('_', " "), |s| s.string().to_owned())
            })
            .collect::<Vec<_>>()
            .join(", ")
    }

    fn voice(&self) -> Option<(&'static str, f64)> {
        if self.quality.field("raw_h1_h2_suppressed_at_high_f0") == &Json::Bool(true) {
            return None;
        }
        let preferred = self.quality.field("preferred_metric").string();
        let variants = [
            ("h1_a3", "H1*-A3*"),
            ("corrected_h1_h2", "Corrected H1*-H2*"),
            ("raw_h1_h2", "Raw H1-H2"),
        ];
        let mut values = variants.into_iter().filter_map(|(key, label)| {
            Some((key, label, self.quality.number(&format!("{key}_db"))?))
        });
        let (_, label, value) = values
            .clone()
            .find(|(key, _, _)| *key == preferred)
            .or_else(|| values.next())?;
        Some((label, value))
    }

    fn coverage(&self) -> (usize, usize) {
        let count = |key| self.per.number(key).unwrap_or_default() as usize;
        (count("segment_count"), count("vowel_class_count"))
    }

    fn version(&self, path: &str) -> &str {
        let versions = self.analysis.field("analysis_method_version");
        let leaf = path.rsplit_once('.').map_or(path, |(_, name)| name);
        let version = versions
            .get(path)
            .or_else(|| versions.get(leaf))
            .unwrap_or(versions)
            .string();
        if version.is_empty() { "1" } else { version }
    }
}

/// Present stored measurements using the supplied display catalog and goal profile.
///
/// # Errors
/// Rejects invalid JSON, unsupported actions, missing required report fields and non-finite output.
pub fn presentation_json(request: &str) -> Result<String> {
    let data = parse(request)?;
    let result = match data.field("action").string() {
        "timeline" => timeline::resonance(data.field("tracks")),
        "metrics" => Reading::new(&data)?.metrics()?,
        "summary" => text(&Reading::new(&data)?.summary()?),
        "report" => {
            let reading = Reading::new(&data)?;
            let Json::Object(paths) = data.field("paths") else {
                return fail("Missing headline paths");
            };
            let versions = paths
                .iter()
                .map(|(key, path)| (key.clone(), text(reading.version(path.string()))))
                .collect();
            object([
                ("metrics", reading.metrics()?),
                ("summary", text(&reading.summary()?)),
                ("method_versions", Json::Object(versions)),
                ("resonance_f1_f3", timeline::resonance(data.field("tracks"))),
            ])
        }
        _ => return fail("Unknown presentation action"),
    };
    result.dump(false)
}
