"""Static wiring coverage for the Practice surface (practice.js).

practice.js is DOM- and WebSocket-heavy, so (like
``test_realtime_exercise_controls_are_rendered_and_styled``) these tests pin
the contract-critical wiring as source assertions; the branchy display math is
node-tested via practice-logic.js instead.
"""

from __future__ import annotations

from pathlib import Path

STATIC_DIR = Path("src/vocal_analyzer/web/static")


def test_practice_sends_full_exercise_definition_not_id() -> None:
    """The server rejects a bare exercise id — the start config must carry the
    full definition resolved through the exercise library map."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert "state.exercisesById[ex.id] = ex" in source
    assert "state.exercisesById[state.exercise]" in source
    assert "if (exercise) config.exercise = exercise" in source
    # The old broken form must not come back: the raw id string as the config.
    assert "config.exercise = state.exercise;" not in source


def test_practice_locks_exercise_selector_while_running() -> None:
    source = (STATIC_DIR / "practice.js").read_text()

    assert "ui.exerciseSelect.disabled = true" in source
    assert "ui.exerciseSelect.disabled = false" in source
