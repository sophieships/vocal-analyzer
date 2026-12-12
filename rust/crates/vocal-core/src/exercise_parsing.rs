//! The field parsers of `src/vocal_analyzer/exercises/parsing.py`, each naming the field
//! it rejects, and Python's `str()` of a JSON value, which the exercise contracts apply to
//! free-text fields. `str()` is reproduced for every JSON value except that a nested
//! string's `repr` escapes fewer non-ASCII code points (only control, whitespace and a
//! few format characters count as unprintable): Python takes the set from its Unicode
//! database, which differs between the server's Python and Pyodide's. An integer too
//! large for a float is the reference's `OverflowError`, reported with its message.

use std::fmt::Write;

use crate::json::{Json, WireError, float_repr};

pub(crate) type Result<T> = std::result::Result<T, WireError>;

pub(crate) fn fail<T>(message: impl Into<String>) -> Result<T> {
    Err(WireError(message.into()))
}

/// `str.isspace` for one character: Rust's `White_Space` plus the four separators
/// U+001C..U+001F that Python also strips.
pub(crate) fn is_py_space(c: char) -> bool {
    c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c)
}

/// `not value.strip()`.
pub(crate) fn is_blank(value: &str) -> bool {
    value.chars().all(is_py_space)
}

/// The member of `allowed` equal to `value`, as `value not in (...)` decides it.
pub(crate) fn one_of(value: Option<&Json>, allowed: &[&'static str]) -> Option<&'static str> {
    match value {
        Some(Json::Str(text)) => allowed.iter().copied().find(|name| name == text),
        _ => None,
    }
}

/// `parsing.finite`.
pub(crate) fn finite(name: &str, value: Option<&Json>) -> Result<f64> {
    let numeric = numeric(name, value)?;
    if !numeric.is_finite() {
        return fail(format!("{name} must be finite"));
    }
    Ok(numeric)
}

pub(crate) fn numeric(name: &str, value: Option<&Json>) -> Result<f64> {
    Ok(match value {
        Some(Json::Int(value)) => *value as f64,
        Some(Json::Float(value)) => *value,
        Some(Json::BigInt(digits)) => {
            let value: f64 = digits.parse().expect("an integer literal");
            if value.is_infinite() {
                return fail("int too large to convert to float");
            }
            value
        }
        _ => return fail(format!("{name} must be numeric")),
    })
}

pub(crate) fn optional_number(data: &Json, name: &str) -> Result<Option<f64>> {
    match data.get(name) {
        None | Some(Json::Null) => Ok(None),
        value => numeric(name, value).map(Some),
    }
}

/// `parsing.string`.
pub(crate) fn string(data: &Json, key: &str) -> Result<String> {
    match data.get(key) {
        Some(Json::Str(value)) if !value.is_empty() => Ok(value.clone()),
        _ => fail(format!("{key} must be a non-empty string")),
    }
}

/// `parsing.boolean`.
pub(crate) fn boolean(name: &str, value: Option<&Json>) -> Result<bool> {
    match value {
        Some(Json::Bool(value)) => Ok(*value),
        _ => fail(format!("{name} must be a boolean")),
    }
}

/// `parsing.array`: a missing key is an empty array.
pub(crate) fn array<'a>(data: &'a Json, key: &str) -> Result<&'a [Json]> {
    match data.get(key) {
        None => Ok(&[]),
        Some(Json::Array(items)) => Ok(items),
        Some(_) => fail(format!("{key} must be an array")),
    }
}

/// `parsing.mapping`: an object with no keys outside `fields`.
pub(crate) fn mapping<'a>(data: &'a Json, fields: &[&str], name: &str) -> Result<&'a Json> {
    let Json::Object(entries) = data else {
        return fail(format!("{name} must be an object"));
    };
    let mut extra: Vec<&str> = entries
        .iter()
        .map(|(key, _)| key.as_str())
        .filter(|key| !fields.contains(key))
        .collect();
    extra.sort_unstable();
    match extra.first() {
        Some(key) => fail(format!("{name} has unknown field {key}")),
        None => Ok(data),
    }
}

/// A string-or-null field, `None` for a missing key.
pub(crate) fn optional_string(
    value: Option<&Json>,
    name: &str,
    message: &str,
) -> Result<Option<String>> {
    match value {
        None | Some(Json::Null) => Ok(None),
        Some(Json::Str(text)) => Ok(Some(text.clone())),
        Some(_) => fail(format!("{name} {message}")),
    }
}

pub(crate) fn has_duplicate<'a>(ids: impl Iterator<Item = &'a String>) -> bool {
    let ids: Vec<&String> = ids.collect();
    ids.iter()
        .enumerate()
        .any(|(index, id)| ids[..index].contains(id))
}

/// Python's `str(value)` for a value `json.loads` returned.
pub(crate) fn py_str(value: &Json) -> String {
    match value {
        Json::Str(text) => text.clone(),
        other => {
            let mut out = String::new();
            py_repr(other, &mut out);
            out
        }
    }
}

/// Python's `repr(value)`.
fn py_repr(value: &Json, out: &mut String) {
    fn items<'a>(
        out: &mut String,
        items: impl Iterator<Item = (Option<&'a str>, &'a Json)>,
        brackets: [char; 2],
    ) {
        out.push(brackets[0]);
        for (index, (key, item)) in items.enumerate() {
            if index > 0 {
                out.push_str(", ");
            }
            if let Some(key) = key {
                repr_str(key, out);
                out.push_str(": ");
            }
            py_repr(item, out);
        }
        out.push(brackets[1]);
    }
    match value {
        Json::Null => out.push_str("None"),
        Json::Bool(value) => out.push_str(if *value { "True" } else { "False" }),
        Json::Int(value) => write!(out, "{value}").expect("writing to a String"),
        Json::BigInt(digits) => out.push_str(digits),
        Json::Float(value) if value.is_nan() => out.push_str("nan"),
        Json::Float(value) if value.is_infinite() => {
            out.push_str(if *value > 0.0 { "inf" } else { "-inf" });
        }
        Json::Float(value) => out.push_str(&float_repr(*value)),
        Json::Str(text) => repr_str(text, out),
        Json::Array(values) => items(out, values.iter().map(|item| (None, item)), ['[', ']']),
        Json::Object(entries) => items(
            out,
            entries.iter().map(|(key, item)| (Some(key.as_str()), item)),
            ['{', '}'],
        ),
    }
}

/// Python's `repr(str)`.
pub(crate) fn repr_str(text: &str, out: &mut String) {
    let quote = if text.contains('\'') && !text.contains('"') {
        '"'
    } else {
        '\''
    };
    out.push(quote);
    for c in text.chars() {
        let code = u32::from(c);
        match c {
            '\\' => out.push_str("\\\\"),
            '\t' => out.push_str("\\t"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            _ if c == quote => {
                out.push('\\');
                out.push(c);
            }
            ' '..='~' => out.push(c),
            _ if code < 0x7f => write!(out, "\\x{code:02x}").expect("writing to a String"),
            _ if !(c.is_control()
                || is_py_space(c)
                || matches!(code, 0xad | 0x200b..=0x200f | 0x2060..=0x2064 | 0xfeff)) =>
            {
                out.push(c);
            }
            _ if code < 0x100 => write!(out, "\\x{code:02x}").expect("writing to a String"),
            _ if code < 0x10000 => write!(out, "\\u{code:04x}").expect("writing to a String"),
            _ => write!(out, "\\U{code:08x}").expect("writing to a String"),
        }
    }
    out.push(quote);
}
