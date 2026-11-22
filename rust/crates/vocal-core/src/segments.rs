//! The segments and sequences of an exercise from their wire form, and their
//! normalized wire form.
//!
//! Port of `Segment` and `SegmentSequence` (`src/vocal_analyzer/exercises/segments.py`):
//! `from_dict` and `__post_init__` with the reference's checks in its order and its
//! messages, and `to_dict`.

use crate::exercise_parsing::{
    Result, array, boolean, fail, has_duplicate, is_blank, mapping, one_of, optional_string, string,
};
use crate::json::{Json, WireError};

/// `SegmentSequence`.
#[derive(Debug, Clone, PartialEq)]
pub struct SegmentSequence {
    pub id: String,
    pub title: String,
    pub segments: Vec<Segment>,
    pub end: &'static str,
    pub start: &'static str,
    pub description: String,
    pub group: Option<String>,
    pub supplied_group: Option<String>,
}

/// `Segment`.
#[derive(Debug, Clone, PartialEq)]
pub struct Segment {
    pub id: String,
    pub text: Option<String>,
    pub title: Option<String>,
    pub instruction: Option<String>,
    pub syllables: Vec<String>,
    pub feedback: &'static str,
    pub shows_supplied_text: bool,
    pub advance: &'static str,
}

const SEGMENT_FIELDS: [&str; 8] = [
    "id",
    "text",
    "title",
    "instruction",
    "syllables",
    "feedback",
    "shows_supplied_text",
    "advance",
];

/// `Segment.from_dict`: every check after the mapping's is prefixed with `path`.
fn segment(data: &Json, path: &str) -> Result<Segment> {
    mapping(data, &SEGMENT_FIELDS, path)?;
    let parse = || -> Result<Segment> {
        let id = string(data, "id")?;
        let syllables = array(data, "syllables")?;
        if id.chars().count() > 32 || is_blank(&id) {
            return fail("segment id must be 1-32 characters");
        }
        let text = optional_string(data.get("text"), "text", "must be a string or null")?;
        let title = optional_string(data.get("title"), "title", "must be a string or null")?;
        let instruction = optional_string(
            data.get("instruction"),
            "instruction",
            "must be a string or null",
        )?;
        let syllables = syllables
            .iter()
            .map(|item| match item {
                Json::Str(text) if !is_blank(text) => Ok(text.clone()),
                _ => fail("syllables must be non-blank strings"),
            })
            .collect::<Result<Vec<_>>>()?;
        let shows = data.get("shows_supplied_text");
        let shows_supplied_text =
            boolean("shows_supplied_text", shows.or(Some(&Json::Bool(false))))?;
        if shows_supplied_text && text.is_some() {
            return fail("text must be null when shows_supplied_text is true");
        }
        let feedback = match data.get("feedback") {
            None => Some("default"),
            value => one_of(value, &["default", "shown", "hidden"]),
        };
        let feedback = feedback.ok_or_else(|| WireError("unsupported feedback".into()))?;
        let advance = match data.get("advance") {
            None => Some("manual"),
            value => one_of(value, &["manual", "steady", "loop", "take"]),
        };
        let advance = advance.ok_or_else(|| WireError("unsupported advance".into()))?;
        Ok(Segment {
            id,
            text,
            title,
            instruction,
            syllables,
            feedback,
            shows_supplied_text,
            advance,
        })
    };
    parse().map_err(|error| WireError(format!("{path}: {}", error.0)))
}

const SEQUENCE_FIELDS: [&str; 8] = [
    "id",
    "title",
    "segments",
    "end",
    "start",
    "description",
    "group",
    "supplied_group",
];

/// `SegmentSequence.from_dict`: its own checks are prefixed with `path`, its segments'
/// carry their own paths.
pub(crate) fn sequence(data: &Json, path: &str) -> Result<SegmentSequence> {
    mapping(data, &SEQUENCE_FIELDS, path)?;
    let segments = array(data, "segments")?
        .iter()
        .enumerate()
        .map(|(index, row)| segment(row, &format!("{path}.segments[{index}]")))
        .collect::<Result<Vec<_>>>()?;
    let parse = || -> Result<SegmentSequence> {
        let id = string(data, "id")?;
        let title = string(data, "title")?;
        let end = string(data, "end")?;
        let start = string(data, "start")?;
        if is_blank(&id) {
            return fail("sequence id must be non-empty");
        }
        let description = match data.get("description") {
            None => String::new(),
            Some(Json::Str(text)) => text.clone(),
            Some(_) => return fail("title and description must be strings"),
        };
        let end = ["wrap", "stop", "finish"]
            .into_iter()
            .find(|name| *name == end);
        let end = end.ok_or_else(|| WireError("unsupported end".into()))?;
        let start = ["first", "daily"].into_iter().find(|name| *name == start);
        let start = start.ok_or_else(|| WireError("unsupported start".into()))?;
        if segments.is_empty() {
            return fail("segments must not be empty");
        }
        if has_duplicate(segments.iter().map(|segment| &segment.id)) {
            return fail("segment ids must be unique");
        }
        let group_field = |name: &str| match data.get(name) {
            None | Some(Json::Null) => Ok(None),
            Some(Json::Str(text)) if !is_blank(text) => Ok(Some(text.clone())),
            Some(_) => fail(format!("{name} must be a non-empty string or null")),
        };
        let group = group_field("group")?;
        let supplied_group = group_field("supplied_group")?;
        if segments.iter().any(|s| s.shows_supplied_text) && supplied_group.is_none() {
            return fail("shows_supplied_text requires supplied_group");
        }
        Ok(SegmentSequence {
            id,
            title,
            segments: segments.clone(),
            end,
            start,
            description,
            group,
            supplied_group,
        })
    };
    parse().map_err(|error| WireError(format!("{path}: {}", error.0)))
}
