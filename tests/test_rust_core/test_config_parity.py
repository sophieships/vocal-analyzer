"""The Rust wire config reproduces ``RealtimeConfig.from_dict`` and ``to_dict``.

Each case is a JSON text a host could send. The reference is
``json.dumps(RealtimeConfig.from_dict(json.loads(text)).to_dict(), allow_nan=False)``, as
the browser's worker echoes it; the binding's
``normalize_realtime_config(text)`` must accept exactly what the reference accepts, write
the same normalized JSON byte for byte, and reject the rest with the reference's message.
The cases cover every default, unknown keys, every type check (strings, booleans, floats
where integers are required, null, arrays and objects where numbers are required, an
integer beyond any float), every range and cross-field rule at and beyond its bounds, each
built-in exercise on two profiles, and each check of
``ExerciseDefinition.from_dict``, ``Segment`` and ``SegmentSequence``.

No accepted configuration holds a non-finite float, so the echo never needs ``NaN`` or
``Infinity``: every float field, top-level and in the exercise, its targets and syllable
points, goes through ``_validate_finite`` or ``exercises.parsing.finite``, and each takes
``NaN``, ``Infinity`` and ``-Infinity`` in the table and rejects them. ``summary`` and ``cue``
hold ``str()`` of the value, so a non-finite one is the text ``nan`` or ``inf``.

All exact: parsing is a decision on JSON tokens, the normalized floats are the parsed
floats (``float()`` of an integer is the correctly rounded value on both sides), and the
only arithmetic, ``separation_policy``'s ``2 ** (tol / 1200)``, lies 4.3 Hz or more from
its threshold in the catalog. An integer too large for a float raises ``OverflowError``
in the exercise parsers; the binding raises ``ValueError`` with the same message.

A top-level value that is not an object fails in the reference during key validation
or schema version lookup, mostly with ``TypeError``. The binding raises ``ValueError``
with the same message (``NON_OBJECT``). Both readers give a stable message for a list
with a nested list or object among its keys.
Where that message depends on the set's iteration order (a list whose unknown items are
not all strings, not all of one type and not all numbers in a total order) the binding
says "RealtimeConfig must be an object" instead, asserted as a difference.

One difference is asserted as such: the reference writes a non-string ``summary`` or
``cue`` with ``str()``, whose ``repr`` escapes the characters ``str.isprintable()``
rejects. That set comes from the running Python's Unicode database, which differs between
the server's Python and Pyodide's, so the binding escapes only ASCII controls, Python's
whitespace and controls, and a fixed list of invisible format characters, and passes other
non-printable characters (private use, unassigned, most format characters) through. No
app path sends such a value: the page's exercises are ``ExerciseDefinition.to_dict``
output, whose ``summary`` and ``cue`` are strings.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any

import pytest
import vocal_analyzer_core

from tests.helpers.exercises import exercises_by_id
from tests.test_rust_core.analyzer_config import ENABLED_METRICS
from vocal_analyzer.realtime.models import RealtimeConfig

SCHEMA = {"schema_version": "realtime-config-v1"}
ALL_METRICS = list(ENABLED_METRICS)


def _library_exercises() -> list[dict[str, Any]]:
    wide = exercises_by_id(150.0, 180.0, 220.0).values()
    narrow = exercises_by_id(168.0, 180.0, 192.0).values()
    return [exercise.to_dict() for exercise in [*wide, *narrow]]


def _exercise(**changes: Any) -> dict[str, Any]:
    base = exercises_by_id(150.0, 180.0, 220.0)["constant-pitch"].to_dict()
    del base["separation_policy"]
    base.update(changes)
    return {key: value for key, value in base.items() if value is not _MISSING}


_MISSING = object()


def _sequence(**changes: Any) -> dict[str, Any]:
    sequence = {
        "id": "chain-1",
        "title": "ee",
        "segments": [_segment()],
        "end": "wrap",
        "start": "first",
    }
    sequence.update(changes)
    return {key: value for key, value in sequence.items() if value is not _MISSING}


def _segment(**changes: Any) -> dict[str, Any]:
    segment: dict[str, Any] = {"id": "s-1", "text": "see"}
    segment.update(changes)
    return {key: value for key, value in segment.items() if value is not _MISSING}


def _with_sequences(*sequences: dict[str, Any], **changes: Any) -> dict[str, Any]:
    return _exercise(sequences=list(sequences), **changes)


def _rows(table: dict[str, list[Any]]) -> list[tuple[str, list[Any]]]:
    return list(table.items())


def _config(**changes: Any) -> str:
    return json.dumps({**SCHEMA, **changes})


NON_FINITE = [math.nan, math.inf, -math.inf]

TOP_LEVEL = [
    _config(),
    json.dumps({}),
    json.dumps({"schema_version": 1}),
    _config(schema_version="realtime-config-v0"),
    _config(foo=1, bar=2, zed=3),
    _config(
        sample_rate_hz=48_000,
        channel_count=2,
        pitch_floor_hz=60,
        pitch_ceiling_hz=900.5,
        min_level_dbfs=-0.0,
        enabled_metrics=ALL_METRICS,
        rolling_window_s=30,
        packet_duration_s=1,
        exercise=None,
    ),
    '{"schema_version": "realtime-config-v1", "sample_rate_hz": 44100, "sample_rate_hz": 7}',
    '  {"schema_version": "realtime-config-v1"}  \n',
    '{"schema_version": "realtime-config-v1", "pitch_floor_hz": NaN}',
    '{"schema_version": "realtime-config-v1", "pitch_floor_hz": -Infinity}',
    '{"schema_version": "realtime-config-v1", "pitch_floor_hz": 1e400}',
    '{"schema_version": "realtime-config-v1", "pitch_ceiling_hz": ' + "9" * 400 + "}",
    '{"schema_version": "realtime-config-v1", "sample_rate_hz": ' + "4" * 40 + "}",
    '{"schema_version": "realtime-config-v1", "sample_rate_hz": -' + "4" * 40 + "}",
    *[
        _config(**{key: value})
        for key, values in _rows(
            {
                "sample_rate_hz": [16_000.0, True, "48000", None, 7_999, 8_000, 192_000, 192_001],
                "channel_count": [0, 1, 2, 3, True, 1.0],
                "pitch_floor_hz": [
                    "75",
                    True,
                    None,
                    [75],
                    {"hz": 75},
                    0,
                    -1,
                    1e-300,
                    599.9,
                    600,
                    *NON_FINITE,
                ],
                "pitch_ceiling_hz": [0, -0.0, 75, 75.5, False, *NON_FINITE],
                "min_level_dbfs": [-120, -120.0000001, 0, 0.0000001, -50, "x", None, *NON_FINITE],
                "enabled_metrics": [
                    [],
                    ["levels", "levels"],
                    "levels",
                    None,
                    [1],
                    ["foo"],
                    {},
                    ["pitch", None],
                    ["resonance", "rolling_pitch"],
                ],
                "rolling_window_s": [0.1, 30.0, 0.0999, 30.0001, 2, True, *NON_FINITE],
                "packet_duration_s": [0.01, 1.0, 0.0099, 1.0001, 0.02, "0.02", *NON_FINITE],
                "exercise": [None, [], "x", 1, False],
            }
        )
        for value in values
    ],
    _config(rolling_window_s=0.1, packet_duration_s=0.2),
    _config(rolling_window_s=0.5, packet_duration_s=0.5),
]

EXERCISES = [
    *[_config(enabled_metrics=ALL_METRICS, exercise=item) for item in _library_exercises()],
    *[_config(exercise=item) for item in _library_exercises()],
    *[
        _config(enabled_metrics=ALL_METRICS, exercise=_exercise(**{key: value}))
        for key, values in _rows(
            {
                "targets": [
                    _MISSING,
                    None,
                    {},
                    [],
                    [1],
                    [{"time_s": 0.0}],
                    [{"value": 180.0}],
                    [{"time_s": 0.0, "value": 180.0, "zeta": 1, "alpha": 2}],
                    [{"time_s": -0.0, "value": 180.0}],
                    [{"time_s": -1.0, "value": 180.0}],
                    [{"time_s": 0.0, "value": 0.0}],
                    [{"time_s": 0.0, "value": "180"}],
                    [{"time_s": True, "value": 180.0}],
                    [{"time_s": 0.5, "value": 180.0}],
                    [{"time_s": 0.0, "value": 180.0}, {"time_s": 99.0, "value": 190.0}],
                    [
                        {"time_s": 2.0, "value": 200.0},
                        {"time_s": 0.0, "value": 180.0},
                        {"time_s": 2.0, "value": 210.0},
                        {"time_s": 1, "value": 190},
                    ],
                    [{"time_s": 0.0, "value": 180.0}, {"time_s": -0.0, "value": 170.0}],
                    *([{"time_s": 0.0, "value": value}] for value in NON_FINITE),
                    *(
                        [{"time_s": 0.0, "value": 180.0}, {"time_s": t, "value": 1.0}]
                        for t in NON_FINITE
                    ),
                ],
                "schema_version": [_MISSING, "", 2, "exercise-definition-v1"],
                "id": [_MISSING, "", None],
                "title": [_MISSING, "", 3],
                "kind": ["", "free_talk", None],
                "metric": ["pitch", 1],
                "duration_s": [_MISSING, "8", 0, -1.0, 8, True, None, 10**400, *NON_FINITE],
                "tolerance": [_MISSING, 0.0, -5, 25, [25], *NON_FINITE],
                "tolerance_unit": [_MISSING, "hz", "Hz", 5, None, ["cents"]],
                "scoring_enabled": [False, 1, None, "true"],
                "guardrail": [_MISSING, None, "pitch_band", ["pitch_band"], "other"],
                "summary": [
                    _MISSING,
                    None,
                    1,
                    -2.5,
                    1e22,
                    True,
                    ["a", "b'c", 'd"e', "f'g\"h", "\\", "\n\t\x01", "é\u2003\U0001f600"],
                    {"k": [None, 1.5], "x": {"y": False}},
                    *NON_FINITE,
                ],
                "cue": ["", "é", 0.1, [math.inf]],
                "stage_kind": [_MISSING, "warmup", "phrase", "carryover", "cooldown", None, 1],
                "sequences": [_MISSING, None, {}, "x", [], [1]],
                "syllable_points": [
                    _MISSING,
                    None,
                    [{"time_s": 1.0, "value": 1.0}],
                    [{"time_s": 99.0, "value": 1.0}],
                    [{"time_s": 1.0, "value": -1.0}],
                    [{"time_s": 1.0}],
                    [{"time_s": 1.0, "value": 1.0, "extra": 0}],
                    *([{"time_s": 1.0, "value": value}] for value in NON_FINITE),
                    *([{"time_s": t, "value": 1.0}] for t in NON_FINITE),
                ],
                "zzz_unknown": [1],
            }
        )
        for value in values
    ],
]

SequenceCase = tuple[tuple[dict[str, Any], ...], dict[str, Any]]
SEQUENCE_CASES: list[SequenceCase] = [
    ((_sequence(),), {}),
    ((_sequence(description="d", group="g"), _sequence(id="chain-2", group="g")), {}),
    ((_sequence(id="a"), _sequence(id="a")), {}),
    ((_sequence(extra=1, another=2),), {}),
    ((_sequence(id=_MISSING),), {}),
    ((_sequence(id=" \x1c\t"),), {}),
    ((_sequence(id="\u3000"),), {}),
    ((_sequence(title=""),), {}),
    ((_sequence(end="loop"),), {}),
    ((_sequence(end=None),), {}),
    ((_sequence(start="last"),), {}),
    ((_sequence(segments=[]),), {}),
    ((_sequence(segments=None),), {}),
    ((_sequence(segments=[1]),), {}),
    ((_sequence(description=4),), {}),
    ((_sequence(group=" "),), {}),
    ((_sequence(group=3),), {}),
    ((_sequence(supplied_group=""),), {}),
    ((_sequence(supplied_group="g", group="g"),), {}),
    ((_sequence(supplied_group="g", group="g"), _sequence(id="b", group="g")), {}),
    ((_sequence(supplied_group="h"), _sequence(id="b", group="g")), {}),
    ((_sequence(segments=[_segment(), _segment()]),), {}),
    ((_sequence(segments=[_segment(), _segment(id="s-2", bogus=1)]),), {}),
    ((_sequence(segments=[_segment(id="")]),), {}),
    ((_sequence(segments=[_segment(id="x" * 32)]),), {}),
    ((_sequence(segments=[_segment(id="é" * 33)]),), {}),
    ((_sequence(segments=[_segment(id="  ")]),), {}),
    ((_sequence(segments=[_segment(text=5)]),), {}),
    ((_sequence(segments=[_segment(title=[], instruction="i")]),), {}),
    ((_sequence(segments=[_segment(instruction=False)]),), {}),
    ((_sequence(segments=[_segment(syllables="ab")]),), {}),
    ((_sequence(segments=[_segment(syllables=["a", " "])]),), {}),
    ((_sequence(segments=[_segment(syllables=["a", 1])]),), {}),
    ((_sequence(segments=[_segment(syllables=["a"])]),), {}),
    (
        (_sequence(segments=[_segment(syllables=["a"])]),),
        {"syllable_points": [{"time_s": 1.0, "value": 1.0}]},
    ),
    ((_sequence(segments=[_segment(shows_supplied_text="no")]),), {}),
    ((_sequence(segments=[_segment(shows_supplied_text=True)]),), {}),
    ((_sequence(segments=[_segment(text=None, shows_supplied_text=True)]),), {}),
    (
        (
            _sequence(
                supplied_group="g",
                segments=[_segment(text=_MISSING, shows_supplied_text=True)],
            ),
            _sequence(id="b", group="g"),
        ),
        {},
    ),
    ((_sequence(segments=[_segment(feedback="shown", advance="loop")]),), {}),
    ((_sequence(segments=[_segment(feedback="loud")]),), {}),
    ((_sequence(segments=[_segment(feedback=None)]),), {}),
    ((_sequence(segments=[_segment(advance="later")]),), {}),
    ((_sequence(segments=[_segment(advance="steady")]),), {}),
    ((_sequence(segments=[_segment(advance="steady")]),), {"scoring_enabled": False}),
]
SEQUENCES = [
    _config(exercise=_with_sequences(*sequences, **changes))
    for sequences, changes in SEQUENCE_CASES
]


NON_OBJECT = [
    "[]",
    "[1]",
    "[1, 2.5, true, -0.0, 0]",
    "[true, 1]",
    "[null, null]",
    "[NaN]",
    "[100000000000000000000000, 1e300, -100000000000000000000000, -1e300]",
    "[9223372036854775808, 9.223372036854775808e18]",
    "[-9223372036854775809, -9.223372036854775808e18]",
    '["sample_rate_hz", "exercise"]',
    '["schema_version"]',
    '["schema_version", "zed", "abc", "zed", "exercise"]',
    '""',
    '"schema_version"',
    '"é a\\u0001"',
    "0",
    "-1.5",
    "1e400",
    "100000000000000000000000",
    "NaN",
    "null",
    "true",
    "false",
]
ORDER_DEPENDENT = ['["x", 1]', "[null, 1]", "[NaN, 1]", '[1, "schema_version", "x"]']


def _reference(text: str) -> tuple[str, str]:
    try:
        config = RealtimeConfig.from_dict(json.loads(text))
    except (TypeError, ValueError, OverflowError) as error:
        return "error", str(error)
    return "ok", json.dumps(config.to_dict(), allow_nan=False)


def _rust(text: str) -> tuple[str, str]:
    try:
        return "ok", vocal_analyzer_core.normalize_realtime_config(text)
    except ValueError as error:
        return "error", str(error)


CONFIG_CASES = {
    "top-level": TOP_LEVEL,
    "non-object": NON_OBJECT,
    "exercise": EXERCISES,
    "sequence": SEQUENCES,
}


@pytest.mark.parametrize(
    "text",
    [text for cases in CONFIG_CASES.values() for text in cases],
    ids=[
        f"{group}-{index}" for group, cases in CONFIG_CASES.items() for index in range(len(cases))
    ],
)
def test_config_matches_the_reference(text: str) -> None:
    assert _rust(text) == _reference(text)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ('["x", [1], {}]', "RealtimeConfig keys cannot contain values of type 'list'"),
        (
            '[{"schema_version": "realtime-config-v1"}]',
            "RealtimeConfig keys cannot contain values of type 'dict'",
        ),
    ],
)
def test_unhashable_config_keys_report_the_type(text: str, message: str) -> None:
    match = rf"\A{re.escape(message)}\Z"
    with pytest.raises(TypeError, match=match):
        RealtimeConfig.from_dict(json.loads(text))
    with pytest.raises(ValueError, match=match):
        vocal_analyzer_core.normalize_realtime_config(text)


def test_the_table_covers_both_outcomes_of_each_part() -> None:
    for cases in (TOP_LEVEL, EXERCISES, SEQUENCES):
        outcomes = {_reference(text)[0] for text in cases}
        assert outcomes == {"ok", "error"}


@pytest.mark.parametrize("text", ORDER_DEPENDENT)
def test_an_order_dependent_failure_is_a_plain_rejection(text: str) -> None:
    with pytest.raises(TypeError):
        RealtimeConfig.from_dict(json.loads(text))
    with pytest.raises(ValueError, match=r"^RealtimeConfig must be an object$"):
        vocal_analyzer_core.normalize_realtime_config(text)


def test_a_non_printable_character_in_a_repr_summary_is_kept() -> None:
    text = _config(exercise=_exercise(summary=["\ue000"]))
    assert json.loads(_reference(text)[1])["exercise"]["summary"] == "['\\ue000']"
    assert json.loads(_rust(text)[1])["exercise"]["summary"] == "['\ue000']"


@pytest.mark.parametrize(
    "text",
    ["", "{", '{"schema_version": "realtime-config-v1",}', "{} {}", "[1, 2", '{"a" 1}', "'x'"],
)
def test_malformed_json_is_rejected(text: str) -> None:
    with pytest.raises(json.JSONDecodeError):
        json.loads(text)
    with pytest.raises(ValueError, match=r"line 1 column \d+ \(char \d+\)"):
        vocal_analyzer_core.normalize_realtime_config(text)
