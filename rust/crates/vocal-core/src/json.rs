//! JSON text as Python's `json` module reads and writes it.
//!
//! `parse` accepts what `json.loads` accepts, nested at most `MAX_DEPTH` arrays and
//! objects deep, and keeps the distinctions the reference's validation reads: an integer literal against a float literal, `NaN`, `Infinity` and
//! `-Infinity`, object keys in first-insertion order with the last duplicate's value.
//! `Json::dump` writes what `json.dumps` writes with its default arguments: separators
//! `", "` and `": "`, ASCII-only strings with lowercase `\u` escapes, and floats in
//! Python's `repr` form. A lone surrogate escape, which Python keeps in a `str`, is an
//! error here.

use std::fmt::Write;

/// A message the reference raises as `ValueError`, for errors with runtime text.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WireError(pub String);

impl From<crate::InvalidArgument> for WireError {
    fn from(error: crate::InvalidArgument) -> Self {
        Self(error.0.to_owned())
    }
}

/// A JSON value with Python's number types.
#[derive(Debug, Clone, PartialEq)]
pub enum Json {
    Null,
    Bool(bool),
    Int(i64),
    /// An integer literal outside `i64`, as written.
    BigInt(String),
    Float(f64),
    Str(String),
    Array(Vec<Json>),
    Object(Vec<(String, Json)>),
}

// A Rust caller can construct BigInt directly, bypassing the JSON reader.
fn integer_literal(text: &str) -> bool {
    let digits = text.strip_prefix('-').unwrap_or(text);
    digits == "0"
        || (!digits.is_empty()
            && !digits.starts_with('0')
            && digits.bytes().all(|b| b.is_ascii_digit()))
}

impl Json {
    /// The name of the Python type `json.loads` returns for this value.
    pub fn type_name(&self) -> &'static str {
        match self {
            Self::Null => "NoneType",
            Self::Bool(_) => "bool",
            Self::Int(_) | Self::BigInt(_) => "int",
            Self::Float(_) => "float",
            Self::Str(_) => "str",
            Self::Array(_) => "list",
            Self::Object(_) => "dict",
        }
    }

    pub fn get(&self, key: &str) -> Option<&Json> {
        match self {
            Self::Object(entries) => entries.iter().find(|(name, _)| name == key).map(|e| &e.1),
            _ => None,
        }
    }

    pub(crate) fn as_f64(&self) -> Option<f64> {
        match self {
            Self::Int(value) => Some(*value as f64),
            Self::Float(value) => Some(*value),
            Self::BigInt(digits) if integer_literal(digits) => digits.parse().ok(),
            _ => None,
        }
    }

    /// The text `json.dumps(value)` writes.
    ///
    /// # Errors
    /// Rejects malformed integer literals and, when `allow_nan` is false, non-finite floats.
    pub fn dump(&self, allow_nan: bool) -> Result<String, WireError> {
        let mut out = String::new();
        self.write(&mut out, allow_nan)?;
        Ok(out)
    }

    fn write(&self, out: &mut String, allow_nan: bool) -> Result<(), WireError> {
        match self {
            Self::Null => out.push_str("null"),
            Self::Bool(value) => out.push_str(if *value { "true" } else { "false" }),
            Self::Int(value) => write_integer(out, *value),
            Self::BigInt(digits) if integer_literal(digits) => out.push_str(digits),
            Self::BigInt(_) => return Err(WireError("Invalid integer literal".into())),
            Self::Float(value) if value.is_finite() => out.push_str(&float_repr(*value)),
            Self::Float(_) if !allow_nan => {
                return Err(WireError(
                    "Out of range float values are not JSON compliant".into(),
                ));
            }
            Self::Float(value) => out.push_str(if value.is_nan() {
                "NaN"
            } else if *value > 0.0 {
                "Infinity"
            } else {
                "-Infinity"
            }),
            Self::Str(text) => write_string(out, text),
            Self::Array(items) => {
                out.push('[');
                for (index, item) in items.iter().enumerate() {
                    if index > 0 {
                        out.push_str(", ");
                    }
                    item.write(out, allow_nan)?;
                }
                out.push(']');
            }
            Self::Object(entries) => {
                out.push('{');
                for (index, (key, value)) in entries.iter().enumerate() {
                    if index > 0 {
                        out.push_str(", ");
                    }
                    write_string(out, key);
                    out.push_str(": ");
                    value.write(out, allow_nan)?;
                }
                out.push('}');
            }
        }
        Ok(())
    }
}

pub(crate) fn write_integer(out: &mut String, value: i64) {
    if write!(out, "{value}").is_err() {
        unreachable!("i64 Display only propagates sink errors and String writes cannot fail");
    }
}

pub(crate) fn write_escape(out: &mut String, code: u32, width: usize) {
    out.push_str(match width {
        2 => r"\x",
        4 => r"\u",
        8 => r"\U",
        _ => unreachable!("escape widths are fixed by the wire formats"),
    });
    if write!(out, "{code:0width$x}").is_err() {
        unreachable!("u32 LowerHex only propagates sink errors and String writes cannot fail");
    }
}

/// `json.dumps`'s string with `ensure_ascii=True`.
fn write_string(out: &mut String, text: &str) {
    out.push('"');
    for c in text.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{8}' => out.push_str("\\b"),
            '\u{c}' => out.push_str("\\f"),
            ' '..='~' => out.push(c),
            _ => {
                let mut units = [0u16; 2];
                for unit in c.encode_utf16(&mut units) {
                    write_escape(out, u32::from(*unit), 4);
                }
            }
        }
    }
    out.push('"');
}

/// Python's `repr(float)`. Finite values use the shortest digits that round-trip, in
/// positional form for decimal exponents -4 to 15 and in scientific form otherwise.
///
/// # Panics
/// Only if Rust's scientific formatter omits the integer exponent on a finite value.
pub fn float_repr(value: f64) -> String {
    if value.is_nan() {
        return "nan".into();
    }
    if value.is_infinite() {
        return if value > 0.0 { "inf" } else { "-inf" }.into();
    }
    // `{:e}` writes the shortest digits that round-trip. Where two such digit strings lie
    // equally close to the value, Python takes the even one, as `{:.*e}`'s correctly
    // rounded digits do; those are kept when they round-trip too.
    let shortest = format!("{value:e}");
    let precision = shortest
        .bytes()
        .take_while(|&b| b != b'e')
        .filter(u8::is_ascii_digit)
        .count()
        - 1;
    let rounded = format!("{value:.precision$e}");
    let scientific = if rounded.parse::<f64>() == Ok(value) {
        rounded
    } else {
        shortest
    };
    let Some((mantissa, exponent)) = scientific
        .split_once('e')
        .and_then(|(m, e)| e.parse::<i32>().ok().map(|n| (m, n)))
    else {
        unreachable!("finite f64 LowerExp exponents are integers from -324 through 308");
    };
    let (sign, mantissa) = match mantissa.strip_prefix('-') {
        Some(rest) => ("-", rest),
        None => ("", mantissa),
    };
    let digits: String = mantissa.chars().filter(|c| *c != '.').collect();
    if !(-4..16).contains(&exponent) {
        let (head, tail) = digits.split_at(1);
        let point = if tail.is_empty() { "" } else { "." };
        let exponent_sign = if exponent < 0 { '-' } else { '+' };
        return format!(
            "{sign}{head}{point}{tail}e{exponent_sign}{:02}",
            exponent.abs()
        );
    }
    if exponent < 0 {
        let zeros = "0".repeat((-exponent - 1) as usize);
        return format!("{sign}0.{zeros}{digits}");
    }
    let whole = exponent as usize + 1;
    if digits.len() <= whole {
        format!("{sign}{digits}{}.0", "0".repeat(whole - digits.len()))
    } else {
        format!("{sign}{}.{}", &digits[..whole], &digits[whole..])
    }
}

/// A JSON object from `(key, value)` pairs, in order.
pub fn object<const N: usize>(entries: [(&str, Json); N]) -> Json {
    Json::Object(entries.map(|(key, value)| (key.to_owned(), value)).into())
}

/// The deepest nesting of arrays and objects `parse` reads. The parser recurses once per
/// level, so a deeper text is refused before it can exhaust the native or WebAssembly
/// stack; Python's decoder raises `RecursionError` at its own limit instead.
pub const MAX_DEPTH: usize = 128;

/// `json.loads(text)`.
///
/// # Errors
/// Rejects malformed input, lone surrogate escapes and nesting beyond [`MAX_DEPTH`].
pub fn parse(text: &str) -> Result<Json, WireError> {
    let mut parser = Parser {
        bytes: text.as_bytes(),
        text,
        at: 0,
        depth: 0,
    };
    parser.skip_whitespace();
    let value = parser.value()?;
    parser.skip_whitespace();
    if parser.at != parser.bytes.len() {
        return Err(parser.error("Extra data"));
    }
    Ok(value)
}

struct Parser<'a> {
    bytes: &'a [u8],
    text: &'a str,
    at: usize,
    /// Arrays and objects open around `at`.
    depth: usize,
}

impl Parser<'_> {
    fn error(&self, message: &str) -> WireError {
        self.error_at(self.at, message)
    }

    /// `JSONDecodeError`'s text for the byte offset `at`: the position is counted in
    /// characters, the line and column from 1.
    fn error_at(&self, at: usize, message: &str) -> WireError {
        let before = &self.text[..at];
        let line = before.matches('\n').count() + 1;
        let column = before
            .rsplit('\n')
            .next()
            .map_or(0, |last| last.chars().count())
            + 1;
        let char = before.chars().count();
        WireError(format!(
            "{message}: line {line} column {column} (char {char})"
        ))
    }

    fn skip_whitespace(&mut self) {
        while matches!(self.bytes.get(self.at), Some(b' ' | b'\t' | b'\n' | b'\r')) {
            self.at += 1;
        }
    }

    fn eat(&mut self, literal: &str) -> bool {
        let found = self
            .bytes
            .get(self.at..)
            .is_some_and(|rest| rest.starts_with(literal.as_bytes()));
        if found {
            self.at += literal.len();
        }
        found
    }

    fn value(&mut self) -> Result<Json, WireError> {
        let constants = [
            ("null", Json::Null),
            ("true", Json::Bool(true)),
            ("false", Json::Bool(false)),
            ("NaN", Json::Float(f64::NAN)),
            ("Infinity", Json::Float(f64::INFINITY)),
            ("-Infinity", Json::Float(f64::NEG_INFINITY)),
        ];
        for (literal, value) in constants {
            if self.eat(literal) {
                return Ok(value);
            }
        }
        match self.bytes.get(self.at) {
            Some(b'"') => self.string().map(Json::Str),
            Some(&open @ (b'[' | b'{')) => {
                if self.depth == MAX_DEPTH {
                    return Err(self.error(&format!("Nesting deeper than {MAX_DEPTH} levels")));
                }
                self.depth += 1;
                let nested = if open == b'[' {
                    self.array()
                } else {
                    self.object()
                };
                self.depth -= 1;
                nested
            }
            Some(b'-' | b'0'..=b'9') => self.number(),
            _ => Err(self.error("Expecting value")),
        }
    }

    fn digits(&mut self) -> usize {
        let start = self.at;
        while self.bytes.get(self.at).is_some_and(u8::is_ascii_digit) {
            self.at += 1;
        }
        self.at - start
    }

    /// `-?(0|[1-9]\d*)(\.\d+)?([eE][-+]?\d+)?`, as `json.scanner` matches it.
    fn number(&mut self) -> Result<Json, WireError> {
        let start = self.at;
        self.eat("-");
        if self.eat("0") {
        } else if self.digits() == 0 {
            return Err(self.error_at(start, "Expecting value"));
        }
        let integer_end = self.at;
        if self.bytes.get(self.at) == Some(&b'.') {
            self.at += 1;
            if self.digits() == 0 {
                self.at = integer_end;
            }
        }
        let fraction_end = self.at;
        if matches!(self.bytes.get(self.at), Some(b'e' | b'E')) {
            self.at += 1;
            if matches!(self.bytes.get(self.at), Some(b'+' | b'-')) {
                self.at += 1;
            }
            if self.digits() == 0 {
                self.at = fraction_end;
            }
        }
        let literal = &self.text[start..self.at];
        if self.at > integer_end {
            return literal
                .parse()
                .map(Json::Float)
                .map_err(|_| self.error_at(start, "Expecting value"));
        }
        Ok(match literal.parse::<i64>() {
            Ok(value) => Json::Int(value),
            Err(_) => Json::BigInt(literal.to_owned()),
        })
    }

    /// Four hex digits after a `\\u`; an error points at the `u`.
    fn hex4(&mut self) -> Result<u32, WireError> {
        let hex = self.text.get(self.at..self.at + 4).unwrap_or("");
        match u32::from_str_radix(hex, 16) {
            Ok(unit) if hex.bytes().all(|b| b.is_ascii_hexdigit()) => {
                self.at += 4;
                Ok(unit)
            }
            _ => Err(self.error_at(self.at - 1, "Invalid \\uXXXX escape")),
        }
    }

    /// A string from its opening quote; each error points where `json.decoder` points.
    fn string(&mut self) -> Result<String, WireError> {
        let quote = self.at;
        let unterminated =
            |parser: &Self| parser.error_at(quote, "Unterminated string starting at");
        self.at += 1;
        let mut out = String::new();
        loop {
            let Some(c) = self.text[self.at..].chars().next() else {
                return Err(unterminated(self));
            };
            let at = self.at;
            self.at += c.len_utf8();
            match c {
                '"' => return Ok(out),
                '\0'..='\u{1f}' => return Err(self.error_at(at, "Invalid control character at")),
                '\\' => {
                    let escape = self.bytes.get(self.at).copied();
                    if escape.is_none() {
                        return Err(unterminated(self));
                    }
                    self.at += 1;
                    let decoded = match escape {
                        Some(b'"') => '"',
                        Some(b'\\') => '\\',
                        Some(b'/') => '/',
                        Some(b'b') => '\u{8}',
                        Some(b'f') => '\u{c}',
                        Some(b'n') => '\n',
                        Some(b'r') => '\r',
                        Some(b't') => '\t',
                        Some(b'u') => {
                            let mut unit = self.hex4()?;
                            if (0xd800..0xdc00).contains(&unit) && self.eat("\\u") {
                                let low = self.hex4()?;
                                if (0xdc00..0xe000).contains(&low) {
                                    unit = 0x10000 + ((unit - 0xd800) << 10) + (low - 0xdc00);
                                }
                            }
                            char::from_u32(unit)
                                .ok_or_else(|| self.error_at(at, "Lone surrogate"))?
                        }
                        _ => return Err(self.error_at(at, "Invalid \\escape")),
                    };
                    out.push(decoded);
                }
                _ => out.push(c),
            }
        }
    }

    fn array(&mut self) -> Result<Json, WireError> {
        self.at += 1;
        let mut items = Vec::new();
        self.skip_whitespace();
        if self.eat("]") {
            return Ok(Json::Array(items));
        }
        loop {
            self.skip_whitespace();
            items.push(self.value()?);
            self.skip_whitespace();
            if self.eat("]") {
                return Ok(Json::Array(items));
            }
            if !self.eat(",") {
                return Err(self.error("Expecting ',' delimiter"));
            }
        }
    }

    fn object(&mut self) -> Result<Json, WireError> {
        self.at += 1;
        let mut entries: Vec<(String, Json)> = Vec::new();
        self.skip_whitespace();
        if self.eat("}") {
            return Ok(Json::Object(entries));
        }
        loop {
            self.skip_whitespace();
            if self.bytes.get(self.at) != Some(&b'"') {
                return Err(self.error("Expecting property name enclosed in double quotes"));
            }
            let key = self.string()?;
            self.skip_whitespace();
            if !self.eat(":") {
                return Err(self.error("Expecting ':' delimiter"));
            }
            self.skip_whitespace();
            let value = self.value()?;
            // A dict keeps a repeated key at its first position with its last value.
            match entries.iter_mut().find(|(name, _)| *name == key) {
                Some(entry) => entry.1 = value,
                None => entries.push((key, value)),
            }
            self.skip_whitespace();
            if self.eat("}") {
                return Ok(Json::Object(entries));
            }
            if !self.eat(",") {
                return Err(self.error("Expecting ',' delimiter"));
            }
        }
    }
}
