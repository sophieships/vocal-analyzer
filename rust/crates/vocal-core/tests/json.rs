use vocal_core::json::{Json, MAX_DEPTH, float_repr, parse};

#[test]
fn floats_take_python_repr_form() {
    let cases = [
        (f64::NAN, "nan"),
        (f64::INFINITY, "inf"),
        (f64::NEG_INFINITY, "-inf"),
        (0.0, "0.0"),
        (-0.0, "-0.0"),
        (1.0, "1.0"),
        (0.1, "0.1"),
        (100.0, "100.0"),
        (1e-4, "0.0001"),
        (1e-5, "1e-05"),
        (1.5e-7, "1.5e-07"),
        (1e15, "1000000000000000.0"),
        (1e16, "1e+16"),
        (1.2345e20, "1.2345e+20"),
        (5e-324, "5e-324"),
        (1.7976931348623157e308, "1.7976931348623157e+308"),
        // Halfway between two shortest candidates: Python keeps the even digit.
        (982_535_748_654_411.0 + 0.25, "982535748654411.2"),
    ];
    for (value, expected) in cases {
        assert_eq!(float_repr(value), expected);
    }
}

#[test]
fn integer_and_float_literals_stay_distinct() {
    let value = parse("[1, 1.0, 1e0, -0, 123456789012345678901234567890]").unwrap();
    assert_eq!(
        value,
        Json::Array(vec![
            Json::Int(1),
            Json::Float(1.0),
            Json::Float(1.0),
            Json::Int(0),
            Json::BigInt("123456789012345678901234567890".into()),
        ])
    );
    assert_eq!(
        value.dump(true).unwrap(),
        "[1, 1.0, 1.0, 0, 123456789012345678901234567890]"
    );
}

#[test]
fn direct_integer_literals_cannot_emit_other_json_values() {
    for text in ["", "-", "01", "+1", "1.5", "1e3", "1, 2", "NaN"] {
        assert_eq!(
            Json::BigInt(text.into()).dump(true).unwrap_err().0,
            "Invalid integer literal"
        );
    }
}

#[test]
fn a_repeated_key_keeps_its_first_place_and_last_value() {
    let value = parse(r#"{"a": 1, "b": 2, "a": 3}"#).unwrap();
    assert_eq!(value.get("a"), Some(&Json::Int(3)));
    assert_eq!(value.dump(true).unwrap(), r#"{"a": 3, "b": 2}"#);
}

#[test]
fn strings_are_written_ascii_only() {
    let value = Json::Str("é\u{1f600}\"\\\n\u{1}\u{7f}".into());
    assert_eq!(
        value.dump(true).unwrap(),
        r#""\u00e9\ud83d\ude00\"\\\n\u0001\u007f""#
    );
}

#[test]
fn non_finite_floats_need_allow_nan() {
    let value = parse("[NaN, Infinity, -Infinity]").unwrap();
    assert_eq!(value.dump(true).unwrap(), "[NaN, Infinity, -Infinity]");
    assert_eq!(
        value.dump(false).unwrap_err().0,
        "Out of range float values are not JSON compliant"
    );
}

#[test]
fn malformed_text_is_an_error() {
    for text in [
        "",
        "[1,]",
        "[01]",
        "{\"a\" 1}",
        "\"\\ud800\"",
        "1 2",
        "\"a\u{1}\"",
    ] {
        assert!(parse(text).is_err(), "{text:?}");
    }
}

fn nested_arrays(depth: usize) -> String {
    format!("{}0{}", "[".repeat(depth), "]".repeat(depth))
}

#[test]
fn nesting_is_read_to_max_depth_and_refused_beyond_it() {
    let mut deepest = parse(&nested_arrays(MAX_DEPTH)).unwrap();
    for _ in 0..MAX_DEPTH {
        let Json::Array(mut items) = deepest else {
            panic!("expected an array");
        };
        deepest = items.pop().unwrap();
    }
    assert_eq!(deepest, Json::Int(0));

    let error = parse(&nested_arrays(MAX_DEPTH + 1)).unwrap_err();
    assert_eq!(
        error.0,
        format!("Nesting deeper than {MAX_DEPTH} levels: line 1 column 129 (char 128)")
    );
    let objects = format!(
        "{}0{}",
        "{\"a\": ".repeat(MAX_DEPTH + 1),
        "}".repeat(MAX_DEPTH + 1)
    );
    assert!(
        parse(&objects)
            .unwrap_err()
            .0
            .starts_with("Nesting deeper than")
    );
}

#[test]
fn a_million_levels_are_refused_without_exhausting_the_stack() {
    assert!(parse(&nested_arrays(1_000_000)).is_err());
}
