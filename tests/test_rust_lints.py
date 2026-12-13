"""Production Clippy diagnostics can move, but cannot trade places with new ones."""

import json

import pytest

from scripts.rust_lints import check, check_suppressions, diagnostics


def _cargo(*expressions: str, first: int = 1) -> list[str]:
    target = {"name": "vocal_core"}
    lines = []
    for line, expression in enumerate(expressions, first):
        span = {
            "file_name": "crates/vocal-core/src/fft.rs",
            "line_start": line,
            "is_primary": True,
            "text": [{"text": expression}],
        }
        lines.append(
            json.dumps(
                {
                    "reason": "compiler-message",
                    "target": target,
                    "message": {"code": {"code": "clippy::indexing_slicing"}, "spans": [span]},
                }
            )
        )
    return [
        *lines,
        json.dumps({"reason": "compiler-artifact", "target": target}),
        '{"reason":"build-finished","success":true}',
    ]


def test_production_lint_sites_can_move_or_shrink_only():
    targets = {"vocal_core"}
    original = diagnostics(_cargo("bins[i]"), targets)
    recorded = "vocal-core/src/fft.rs indexing_slicing 4b0dfa7273a3\n"
    moved = diagnostics(_cargo("bins[i]", first=40), targets)
    assert check(moved, recorded, recorded, False) == recorded
    for expressions in [("bins[j]",), ("bins[i]", "bins[i]")]:
        with pytest.raises(SystemExit, match="New production Clippy findings"):
            check(diagnostics(_cargo(*expressions), targets), recorded, recorded, True)
    with pytest.raises(SystemExit, match="baseline grew"):
        check(original, recorded, "", False)
    with pytest.raises(SystemExit, match="Stale"):
        check({}, recorded, recorded, False)
    assert check({}, recorded, recorded, True) == ""


def test_missing_wasm_or_partial_cargo_output_fails():
    lines = _cargo("bins[i]")
    with pytest.raises(SystemExit, match="vocal_core_wasm"):
        diagnostics(lines, {"vocal_core_wasm"})
    with pytest.raises(SystemExit, match="Incomplete"):
        diagnostics(lines[:-1], {"vocal_core"})


def test_lint_exceptions_must_be_local(tmp_path):
    module = tmp_path / "lib.rs"
    module.write_text('#[expect(clippy::indexing_slicing, reason = "fixed packet width")]')
    check_suppressions(tmp_path)
    for attr in (
        "#![allow(warnings)]",
        "#[allow(clippy::all)]",
        '#![expect(clippy::unwrap_used, reason = "module")]',
        "#[expect(clippy::panic)]",
    ):
        module.write_text(attr)
        with pytest.raises(SystemExit, match="narrow"):
            check_suppressions(tmp_path)
