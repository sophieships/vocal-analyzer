//! Ordered display rows. Hosts attach their catalog metadata by key.
use super::{Json, Reading, Result, numeric, object, text};

type Extras = Vec<(String, Json)>;

struct Row<'a> {
    key: &'a str,
    label: &'a str,
    unit: &'a str,
    category: &'a str,
    tooltip: &'a str,
    class: &'a str,
    value: Option<f64>,
    formatted: String,
    extras: Extras,
}

impl<'a> Row<'a> {
    fn new(key: &'a str, label: &'a str, unit: &'a str, value: Option<f64>, digits: usize) -> Self {
        let space = if unit.is_empty() || unit == "%" {
            ""
        } else {
            " "
        };
        let formatted = value.map_or_else(String::new, |v| format!("{v:.digits$}{space}{unit}"));
        Self {
            key,
            label,
            unit,
            category: "secondary",
            tooltip: key,
            class: "",
            value,
            formatted,
            extras: vec![],
        }
    }

    fn finish(self) -> Json {
        object([
            ("key", text(self.key)),
            ("label", text(self.label)),
            ("category", text(self.category)),
            ("value", self.value.map_or(Json::Null, Json::Float)),
            ("unit", text(self.unit)),
            ("formatted_value", Json::Str(self.formatted)),
            ("classification", text(self.class)),
            ("tooltip", text(self.tooltip)),
            ("extras", Json::Object(self.extras)),
        ])
    }
}

impl Reading<'_> {
    fn scalars(&self, rows: &mut Vec<Json>, group: &str, source: &Json, category: &str) {
        for spec in self.catalog.field("scalars").field(group).items() {
            let Some(value) = source.number(spec.field("field").string()) else {
                continue;
            };
            let mut row = Row::new(
                spec.field("key").string(),
                spec.field("label").string(),
                spec.field("unit").string(),
                Some(value),
                spec.number("digits").unwrap_or_default() as usize,
            );
            row.category = category;
            rows.push(row.finish());
        }
    }

    fn confidence(&self, key: &str) -> Extras {
        let evidence = self.evidence(key);
        let level = evidence.field("confidence");
        let reasons = evidence.field("reasons").items();
        if level == &Json::Null || (level.string() == "high" && reasons.is_empty()) {
            return vec![];
        }
        vec![
            ("confidence".into(), level.clone()),
            ("confidence_reasons".into(), Json::Array(reasons.to_vec())),
        ]
    }

    fn withheld(&self, mut row: Row, shown: &[&str], rows: &mut Vec<Json>) {
        let evidence = self.evidence(row.key);
        if evidence
            .field("reasons")
            .items()
            .iter()
            .any(|r| shown.contains(&r.string()))
        {
            row.extras = self.confidence(row.key);
            row.extras
                .push(("unavailable_note".into(), Json::Str(self.reasons(evidence))));
            rows.push(row.finish());
        }
    }

    pub(super) fn metrics(&self) -> Result<Json> {
        let mut rows = Vec::new();
        for (key, label, metric, value) in [
            (
                "f0",
                "Fundamental Frequency (F0)",
                "pitch",
                Some(self.median),
            ),
            (
                "formant_dispersion",
                "Resonance",
                "resonance",
                self.whole.number("formant_dispersion_hz"),
            ),
        ] {
            let Some(v) = value else { continue };
            let mut row = Row::new(key, label, "Hz", value, 1);
            row.category = "primary";
            row.class = self.classify(metric, v)?;
            row.extras = self.confidence(metric);
            row.extras
                .push(("target_state".into(), self.target(metric, v)));
            row.extras.push((
                "target_direction".into(),
                self.profile
                    .field("target_directions")
                    .field(metric)
                    .clone(),
            ));
            rows.push(row.finish());
        }
        let coherence = self.analysis.field("f0_tilt_coherence");
        if let Some(score) = coherence.number("score") {
            let mut row = Row::new(
                "f0_tilt_coherence",
                "F0 / Spectral-Tilt Coherence",
                "",
                Some(score),
                2,
            );
            row.class = coherence.field("classification").string();
            row.category = "coherence";
            row.formatted = format!("{} ({score:.2})", row.class);
            row.extras = self.confidence(row.key);
            rows.push(row.finish());
        }
        self.scalars(&mut rows, "expressiveness", self.pitch, "secondary");
        let legacy = self.version("pitch.range") == "1";
        let label = if legacy {
            "Pitch Range (Min-Max)"
        } else {
            "Pitch Range (P5-P95)"
        };
        let mut range = Row::new("pitch_range", label, "Hz", self.pitch.number("range"), 1);
        if legacy {
            range.tooltip = "pitch_range_v1";
        }
        if let (Some(low), Some(high)) = (self.pitch.number("p5_hz"), self.pitch.number("p95_hz")) {
            let mut row = Row::new(
                "f0_distribution",
                "F0 Distribution",
                "Hz",
                Some(self.median),
                0,
            );
            row.formatted = format!("{low:.0} / {:.0} / {high:.0} Hz", self.median);
            row.extras = self.pitch.select(&["p5_hz", "p95_hz"]);
            if let Some(iqr) = self.pitch.number("iqr_hz") {
                row.formatted.push_str(&format!(" (IQR {iqr:.0} Hz)"));
                row.extras.push(("iqr_hz".into(), Json::Float(iqr)));
            }
            rows.push(row.finish());
            range.category = "detail";
        }
        rows.push(range.finish());
        self.scalars(&mut rows, "dynamism", self.pitch, "secondary");
        let voiced = numeric("percentage_voiced", self.pitch.get("percentage_voiced"))?;
        let mut row = Row::new("percentage_voiced", "% Voiced", "%", Some(voiced), 0);
        row.formatted = format!("{:.0}%", voiced * 100.);
        rows.push(row.finish());
        self.scalars(&mut rows, "length", self.whole, "secondary");
        let scale = self.analysis.field("resonance_scale");
        let mut row = Row::new(
            "resonance_scale",
            "Resonance scale",
            "",
            scale.number("scale"),
            2,
        );
        if let Some(value) = row.value {
            let delta = (value - 1.) * 100.;
            let sign = if delta >= 0.05 { "+" } else { "" };
            row.formatted = format!("{value:.2}× ({sign}{delta:.1}%)");
            row.extras = scale.select(&[
                "interval_low",
                "interval_high",
                "voiced_s",
                "fit_rms_db",
                "template_variety",
            ]);
            row.extras.extend(self.confidence(row.key));
            rows.push(row.finish());
        } else {
            self.withheld(
                row,
                &[
                    "sample_rate_below_16khz",
                    "too_few_voiced_frames",
                    "scale_out_of_range",
                    "too_little_sound_variety",
                    "competing_scale_minimum",
                ],
                &mut rows,
            );
        }
        self.quality_rows(&mut rows);
        self.detail(&mut rows);
        Ok(Json::Array(rows))
    }

    fn quality_rows(&self, rows: &mut Vec<Json>) {
        let hnr = self.analysis.field("harmonicity").number("mean_hnr_db");
        let mut row = Row::new("hnr_db", "HNR (Voice Clarity)", "dB", hnr, 1);
        row.extras = self.confidence("harmonicity");
        if hnr.is_none() {
            row.formatted = "unavailable".into();
        }
        rows.push(row.finish());
        if let Some((variant, value)) = self.voice() {
            let label = format!("Voice Quality ({variant})");
            let mut row = Row::new("voice_quality", &label, "dB", Some(value), 1);
            if self.median > self.high_f0 {
                row.tooltip = "voice_quality_high_f0";
            }
            row.extras.push(("variant".into(), text(variant)));
            row.extras.extend(self.confidence(row.key));
            rows.push(row.finish());
        }
        let perception = self.analysis.field("voice_quality_perception");
        let mut row = Row::new(
            "voice_quality_perception",
            "Voice-quality perception (PVQD)",
            "CAPE-V VAS",
            perception.number("severity"),
            1,
        );
        if let (Some(value), Some(mae)) = (row.value, perception.number("uncertainty_mae")) {
            row.formatted =
                format!("{value:.1} / 100; typical held-out error (MAE) on PVQD: {mae:.1}");
            row.extras = perception.select(&["model_name", "model_version"]);
            row.extras.push((
                "model_evidence_status".into(),
                perception
                    .get("evidence_status")
                    .cloned()
                    .unwrap_or_else(|| text("externally_validated")),
            ));
            row.extras.extend(perception.select(&[
                "severity",
                "roughness",
                "breathiness",
                "strain",
                "uncertainty_mae",
            ]));
            row.extras.push(("validation_boundary".into(),text("PVQD CAPE-V voice-quality ratings only; not perceived gender, clinical diagnosis, or treatment outcome validation.")));
            rows.push(row.finish());
        } else {
            self.withheld(
                row,
                &[
                    "incompatible_model",
                    "low_signal_quality",
                    "insufficient_features",
                ],
                rows,
            );
        }
        self.scalars(rows, "voice_quality", self.quality, "secondary");
        let sib = self.analysis.field("sibilants");
        if let Some(value) = sib.number("center_of_gravity_hz") {
            let mut row = Row::new(
                "sibilant_cog",
                "Sibilant-Like Fricative CoG",
                "Hz",
                Some(value),
                0,
            );
            row.extras.push((
                "method".into(),
                sib.get("method").cloned().unwrap_or_else(|| text("energy")),
            ));
            row.extras
                .extend(sib.select(&["segment_count", "total_duration_s"]));
            row.extras.extend(self.confidence("sibilants"));
            rows.push(row.finish());
            self.scalars(rows, "sibilants", sib, "detail");
        }
        let speaker = self.analysis.field("speaker_similarity");
        let mut row = Row::new(
            "speaker_similarity",
            "Speaker Similarity (cosine, vs enrolled reference)",
            "",
            speaker.number("cosine_similarity"),
            3,
        );
        if row.value.is_some() {
            row.extras = speaker.select(&[
                "reference_name",
                "embedding_model_name",
                "embedding_model_version",
                "reference_model_name",
                "reference_model_version",
            ]);
            row.extras.extend(self.confidence(row.key));
            rows.push(row.finish());
        } else {
            self.withheld(row, &["model_not_installed"], rows);
        }
    }

    fn detail(&self, rows: &mut Vec<Json>) {
        self.scalars(rows, "formants", self.whole, "detail");
        let ev = self.per.field("evidence");
        if ev != &Json::Null {
            let (segments, classes) = self.coverage();
            let s = if segments == 1 { "" } else { "s" };
            let es = if classes == 1 { "" } else { "es" };
            let mut row = Row::new(
                "per_vowel_coverage",
                "Per-vowel coverage",
                "",
                Some(segments as f64),
                0,
            );
            row.category = "detail";
            row.formatted = format!("{segments} segment{s} / {classes} class{es}");
            row.extras = ev.select(&["segment_count", "vowel_class_count"]);
            row.extras.push((
                "language_model".into(),
                ev.get("language_model")
                    .cloned()
                    .unwrap_or_else(|| text("english_heuristic")),
            ));
            if let Some(stability) = ev.number("mean_stability") {
                row.formatted
                    .push_str(&format!(", stability {stability:.2}"));
                row.extras
                    .push(("mean_stability".into(), Json::Float(stability)));
            }
            if classes < 3 && self.duration >= 3. {
                row.extras
                    .push(("narrow_coverage".into(), Json::Bool(true)));
            }
            rows.push(row.finish());
        }
        for mut row in [
            Row::new("duration_seconds", "Duration", "s", Some(self.duration), 1),
            Row::new("sample_rate", "Sample rate", "Hz", Some(self.rate), 0),
        ] {
            row.category = "detail";
            rows.push(row.finish());
        }
        for (index, warning) in self
            .analysis
            .field("measurement_warnings")
            .items()
            .iter()
            .enumerate()
        {
            let key = format!("warning_{index}");
            let mut row = Row::new(&key, "Measurement warning", "", None, 0);
            row.category = "warning";
            row.tooltip = "";
            row.formatted = warning.string().into();
            if let Json::Object(openings) = self.catalog.field("warning_openings")
                && let Some((reason, _)) = openings
                    .iter()
                    .find(|(_, opening)| row.formatted.starts_with(opening.string()))
            {
                row.extras.push(("reason".into(), text(reason)));
            }
            rows.push(row.finish());
        }
    }
}
