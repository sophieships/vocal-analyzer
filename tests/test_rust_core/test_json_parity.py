"""The core's JSON reader and writer reproduce ``json.loads`` and ``json.dumps``.

``_json_roundtrip(text)`` parses ``text`` and writes it back with the core's writer, the
one every packet and normalized config goes through; it must equal
``json.dumps(json.loads(text))`` byte for byte. Floats are written in Python's ``repr``
form, which both sides derive from the shortest digits that round-trip: compared on
200,000 random bit patterns (every finite one is a float64 the analyzer could publish)
and on the boundaries of the positional range, where ``repr`` switches to scientific
notation below 1e-4 and from 1e16. Strings are written ASCII-only with lowercase
``\\u`` escapes and surrogate pairs; integers of any size are written as given.

The core rejects the text ``json.loads`` rejects, and its error messages are the ones
Python 3.11's ``json`` raises, the floor of the supported versions. Python 3.12 adds the
value to the non-finite float message and 3.13 reports a trailing comma with its own
message at the comma, so the messages are written out here as 3.11 words them.
"""

from __future__ import annotations

import json
import math
import struct

import numpy as np
import pytest
import vocal_analyzer_core

EDGE_FLOATS = [
    0.0,
    -0.0,
    1.0,
    -1.5,
    0.1,
    1 / 3,
    1e-4,
    9.999999999999999e-05,
    1e-5,
    1e15,
    9999999999999998.0,
    1e16,
    1.2345678901234568e17,
    5e-324,
    2.2250738585072014e-308,
    1.7976931348623157e308,
    123456.789,
    100.0,
    1e22,
    -2.5e-07,
]


def _random_floats(count: int) -> list[float]:
    bits = np.random.default_rng(1470).integers(0, 2**64, size=count, dtype=np.uint64)
    values = [struct.unpack("<d", struct.pack("<Q", int(b)))[0] for b in bits]
    scaled = np.random.default_rng(1471).uniform(-1e3, 1e3, size=count // 4).tolist()
    return [value for value in [*values, *scaled] if math.isfinite(value)]


def _roundtrip(text: str) -> str:
    return vocal_analyzer_core._json_roundtrip(text)


@pytest.mark.parametrize("chunk", range(10))
def test_floats_are_written_as_python_repr(chunk: int) -> None:
    values = _random_floats(200_000)[chunk::10] + EDGE_FLOATS
    text = json.dumps(values)
    assert _roundtrip(text) == text


@pytest.mark.parametrize(
    "value",
    [
        {"a": 1, "b": [True, False, None], "c": {"d": "e"}, "": []},
        {"s": 'quote " backslash \\ slash / tab \t newline \n cr \r bs \b ff \f'},
        {"s": "".join(chr(code) for code in range(0x20)) + "\x7f\x80\xff"},
        {"s": "é \u2003 \u2028 \ufeff \U0001f600 \U0010ffff"},
        {"ints": [0, -0, 1, -1, 2**63 - 1, -(2**63), 2**63, 10**40, -(10**40)]},
        [],
        {},
        "plain",
        12,
        3.5,
        None,
    ],
)
def test_values_are_written_as_json_dumps(value: object) -> None:
    text = json.dumps(value)
    assert _roundtrip(text) == text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"a": 1, "b": 2, "a": 3}', '{"a": 3, "b": 2}'),
        (" [ 1 , 2.50 , 1E3 , -0 , -0.0 , 1e400 ] ", "[1, 2.5, 1000.0, 0, -0.0, Infinity]"),
        ('["\\u00e9\\ud83d\\ude00\\/"]', '["\\u00e9\\ud83d\\ude00/"]'),
        ("[NaN, -Infinity]", "[NaN, -Infinity]"),
    ],
)
def test_reading_follows_json_loads(text: str, expected: str) -> None:
    assert json.dumps(json.loads(text)) == expected
    assert _roundtrip(text) == expected


def test_a_non_finite_float_is_refused_without_allow_nan() -> None:
    with pytest.raises(ValueError, match=r"^Out of range float values are not JSON compliant"):
        json.dumps([math.inf], allow_nan=False)
    with pytest.raises(ValueError, match=r"^Out of range float values are not JSON compliant$"):
        vocal_analyzer_core._json_roundtrip("[Infinity]", allow_nan=False)
    assert vocal_analyzer_core._json_roundtrip("[1.5]", allow_nan=False) == "[1.5]"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "Expecting value: line 1 column 1 (char 0)"),
        (" ", "Expecting value: line 1 column 2 (char 1)"),
        ("[1,]", "Expecting value: line 1 column 4 (char 3)"),
        ("[01]", "Expecting ',' delimiter: line 1 column 3 (char 2)"),
        ("nul", "Expecting value: line 1 column 1 (char 0)"),
        ('"\\x"', "Invalid \\escape: line 1 column 2 (char 1)"),
        ('"a\nb"', "Invalid control character at: line 1 column 3 (char 2)"),
        ("1 2", "Extra data: line 1 column 3 (char 2)"),
        ("-", "Expecting value: line 1 column 1 (char 0)"),
        ("1.", "Extra data: line 1 column 2 (char 1)"),
        ("{", "Expecting property name enclosed in double quotes: line 1 column 2 (char 1)"),
        ("[1,\n  2,\n  x]", "Expecting value: line 3 column 3 (char 11)"),
        (
            '{"\u00e9": 1, }',
            "Expecting property name enclosed in double quotes: line 1 column 10 (char 9)",
        ),
        ("\n\n  ]", "Expecting value: line 3 column 3 (char 4)"),
        ('"\\u12"', "Invalid \\uXXXX escape: line 1 column 3 (char 2)"),
        ('"ab\\uZZZZ"', "Invalid \\uXXXX escape: line 1 column 5 (char 4)"),
        ('"\\ud800\\u12"', "Invalid \\uXXXX escape: line 1 column 9 (char 8)"),
        ('"abc', "Unterminated string starting at: line 1 column 1 (char 0)"),
        ('["x', "Unterminated string starting at: line 1 column 2 (char 1)"),
        ('"\\', "Unterminated string starting at: line 1 column 1 (char 0)"),
        ("-a", "Expecting value: line 1 column 1 (char 0)"),
        ("[-]", "Expecting value: line 1 column 2 (char 1)"),
        ('"\u00e9\\q"', "Invalid \\escape: line 1 column 3 (char 2)"),
    ],
)
def test_malformed_text_is_rejected_as_json_loads_rejects_it(text: str, message: str) -> None:
    with pytest.raises(json.JSONDecodeError):
        json.loads(text)
    with pytest.raises(ValueError) as rejected:
        _roundtrip(text)
    assert str(rejected.value) == message


def test_a_lone_surrogate_is_rejected() -> None:
    with pytest.raises(ValueError, match=r"^Lone surrogate: line 1 column 2 \(char 1\)$"):
        _roundtrip('"\\ud800"')


def test_text_nested_past_the_depth_limit_is_refused_by_the_analyzer() -> None:
    deep = "[" * 20_000 + "0" + "]" * 20_000
    refused = r"^Nesting deeper than 128 levels: line 1 column {} \(char {}\)$"
    with pytest.raises(ValueError, match=refused.format(129, 128)):
        vocal_analyzer_core.StreamingAnalyzer(deep)
    analyzer = vocal_analyzer_core.StreamingAnalyzer('{"schema_version": "realtime-config-v1"}')
    with pytest.raises(ValueError, match=refused.format(158, 157)):
        analyzer.accept_pcm_json(bytes(3840), '{"timestamp_s": 0, "unknown": ' + deep + "}")
