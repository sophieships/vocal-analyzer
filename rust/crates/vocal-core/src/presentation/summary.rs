use super::{Json, Reading, Result, numeric};
use std::fmt::Write;

impl Reading<'_> {
    fn lead(&self) -> Result<String> {
        let median = self.median;
        let dispersion = self.whole.number("formant_dispersion_hz");
        if !median.is_finite() {
            return Ok("Median pitch is unavailable.".into());
        }
        let pitch = self.classify("pitch", median)?;
        if pitch.is_empty() {
            let pitch_sentence = format_args!("Your median pitch is {median:.0} Hz.");
            return Ok(match dispersion {
                Some(hz) => {
                    format!("{pitch_sentence} Your resonance (formant dispersion) is {hz:.0} Hz.")
                }
                None => pitch_sentence.to_string(),
            });
        }
        let resonance = dispersion.map_or(Ok(""), |d| self.classify("resonance", d))?;
        if pitch == resonance {
            return Ok(format!(
                "Your median pitch ({median:.0} Hz) and resonance both fall within the {pitch} reference range."
            ));
        }
        let mut lead =
            format!("Your median pitch ({median:.0} Hz) falls within the {pitch} reference range.");
        if !resonance.is_empty() {
            lead.push_str(" Your resonance falls within the ");
            lead.push_str(resonance);
            lead.push_str(" reference range. Pitch and resonance can change separately.");
        }
        Ok(lead)
    }

    fn voice_note(&self) -> Result<String> {
        let limit = self.high_f0;
        let failed = self.quality.field("correction_failed") == &Json::Bool(true);
        if self.quality.field("raw_h1_h2_suppressed_at_high_f0") == &Json::Bool(true) {
            let detail = format_args!(
                "Voice-quality detail is limited for this result because median pitch is above {limit:.0} Hz and no corrected measure was available to feature here."
            );
            let mut note = match self.quality.number("raw_h1_h2_db") {
                Some(raw) => {
                    format!("{detail} Raw H1-H2 ({raw:.1} dB) was retained for compatibility.")
                }
                None => detail.to_string(),
            };
            if failed {
                note.push_str(
                    " The corrected H1-H2 / H1-A3 pipeline also failed for this recording.",
                );
            }
            return Ok(note);
        }
        let Some((label, value)) = self.voice() else {
            let minimum = numeric("minimum_rate", self.catalog.get("minimum_rate"))?;
            if self.rate < minimum {
                return Ok(format!(
                    "Voice-quality detail was skipped for this result because the recording's sample rate is below {} kHz; record at 16 kHz or higher to see H1-H2 / H1-A3 measures.",
                    minimum as u32 / 1000
                ));
            }
            return Ok("Voice-quality detail is unavailable for this result because no usable H1/H2-based measure could be extracted.".into());
        };
        let mut label = label.to_owned();
        if !label.starts_with('H') {
            label[..1].make_ascii_lowercase();
        }
        let detail = format_args!("Voice quality is described with {label} at {value:.1} dB.");
        let mut note = if self.median > limit {
            format!("{detail} It is less reliable when median pitch is above {limit:.0} Hz.")
        } else {
            detail.to_string()
        };
        if failed {
            note.push_str(" Note: the corrected H1-H2 / H1-A3 pipeline failed for this recording, so the value shown is a best-effort raw fallback.");
        }
        Ok(note)
    }

    fn formants_note(&self) -> String {
        let whole = self.whole != &Json::Null;
        let per = self.per != &Json::Null;
        let (segments, classes) = self.coverage();
        let s = if segments == 1 { "" } else { "s" };
        let es = if classes == 1 { "" } else { "es" };
        let mut note = match (whole,per) {
            (true,true) => format!("Per-vowel analysis found {segments} vowel segment{s} across {classes} vowel class{es}. F1, F2 and F3 depend on which vowels were spoken."),
            (true,false) => "Formants are averaged across the whole recording. F1, F2 and F3 depend on which vowels were spoken.".into(),
            (false,true) => format!("Formant values are based on {segments} detected vowel segment{s} across {classes} vowel class{es}, weighted by stability and duration. This result was saved before whole-recording resonance was measured, so it has per-vowel formants only."),
            (false,false) => return "This recording gave no usable formants, so resonance is not measured. Try a longer recording.".into(),
        };
        if whole && self.whole.number("formant_dispersion_hz").is_none() {
            note.push_str(" The formants found did not give a reliable resonance value, so resonance is not measured.");
        }
        if per && classes < 3 && self.duration >= 3. {
            if whole
                && write!(
                    note,
                    " Narrow coverage: this recording included {classes} vowel class{es}."
                )
                .is_err()
            {
                unreachable!(
                    "usize and str Display only propagate sink errors and String writes cannot fail"
                );
            }
            note.push_str(" For broader resonance comparisons, multi-vowel speech samples typically give more representative dispersion estimates than narrow vowel samples. If this was a deliberate sustained vowel, the per-vowel readings still reflect what was spoken.");
        }
        note
    }

    pub(super) fn summary(&self) -> Result<String> {
        let mut parts = vec![self.lead()?, self.voice_note()?];
        let mut confidence = Vec::new();
        for (key, label) in [
            ("pitch", "Pitch"),
            ("resonance", "Resonance"),
            ("voice_quality", "Voice quality"),
        ] {
            let evidence = self.evidence(key);
            let level = evidence.field("confidence").string();
            if !matches!(level, "" | "high") {
                let reasons = self.reasons(evidence);
                let separator = if reasons.is_empty() { "" } else { ": " };
                confidence.push(format!("{label} ({level} confidence{separator}{reasons})"));
            }
        }
        if !confidence.is_empty() {
            parts.push(format!(
                "Measurement confidence: {}.",
                confidence.join("; ")
            ));
        }
        let warnings = self.analysis.field("measurement_warnings").items();
        if !warnings.is_empty() {
            parts.push(format!(
                "Measurement cautions: {}",
                warnings
                    .iter()
                    .map(Json::string)
                    .collect::<Vec<_>>()
                    .join(" ")
            ));
        }
        let voiced = numeric("percentage_voiced", self.pitch.get("percentage_voiced"))?;
        if voiced < 0.5 {
            parts.push(format!("Note: Only {:.0}% of this recording contained voiced speech. For more accurate results, try recording continuous speech or sustained vowels with fewer pauses.",voiced*100.));
        }
        parts.push(self.formants_note());
        if let Some(lower) = self.pitch.number("p5_hz") {
            parts.push(format!("Your habitual lower pitch limit (excluding occasional creak) is around {lower:.0} Hz."));
        }
        Ok(parts.join("\n\n"))
    }
}
