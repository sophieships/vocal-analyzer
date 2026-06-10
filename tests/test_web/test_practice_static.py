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


def test_practice_gauge_choice_is_persisted_via_layout_preferences() -> None:
    """The Pitch/Resonance/Both picker writes the ring block's fields through
    the shared prefs store (catalog-validated server side) and re-renders from
    the store's notifications — never from local state alone."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert "P.patch({ layout: { practice: blocks } }, optimistic)" in source
    assert "window.vaPrefs.subscribe" in source
    assert "L.gaugeFields(" in source
    # Both gauges are defined against their canonical registry field ids.
    assert "f0:" in source
    assert "formant_dispersion:" in source
    # Resonance stays in the family's canonical default unit (dispersion Hz).
    assert "RES_MIN = 400" in source and "RES_MAX = 1600" in source


def test_practice_gauges_read_targets_for_both_metrics() -> None:
    source = (STATIC_DIR / "practice.js").read_text()

    assert "data.targets.pitch" in source
    assert "data.targets.resonance" in source
    assert "state.resonanceTarget" in source


def test_practice_aside_offers_symmetric_target_editing() -> None:
    """Both target rows in the aside read as bands with the same Settings
    affordance — resonance is not a live readout there (the gauges carry live
    values); it shows the targeted dispersion band or an honest 'Not targeted'."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert source.count('text: "Edit target →"') == 2
    assert 'text: "Resonance target · formant dispersion"' in source
    assert '"Not targeted"' in source
    assert "ui.resTargetText.textContent = state.resonanceTarget" in source
    # The old live-dispersion aside readout must not come back.
    assert "ui.dispText" not in source


def test_practice_recap_surfaces_on_stop_and_confirms_saves() -> None:
    """Stop must visibly produce the recap (scrolled into view, numbers before
    actions), and Save must confirm in place with a pointer to Home — hiding
    the panel on save made saved sessions look discarded."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert 'ui.summary.scrollIntoView({ behavior: "smooth", block: "start" })' in source
    assert 'text: "View it on Home →", attrs: { href: "#home" }' in source
    # Saving keeps the recap visible: actions swap for the confirmation note.
    assert 'ui.summaryActions.style.display = "none"' in source
    assert 'ui.savedNote.style.display = ""' in source
    # No double-submit: the button disarms on click and re-arms on failure.
    assert "ui.saveBtn.disabled = true" in source
    assert "ui.saveBtn.disabled = false" in source
    # Stats render before the actions row in the recap section.
    assert source.index("ui.summaryStats,") < source.index("ui.summaryActions,")


def test_practice_status_dot_pulses_only_while_live() -> None:
    """The bar's green ping next to "Stopped." read as still recording — the
    dot starts idle, arms on session start, and idles again on teardown."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert 'el("span", { class: "dot-live idle"' in source
    assert 'ui.liveDot.classList.remove("idle")' in source
    assert 'ui.liveDot.classList.add("idle")' in source


def test_practice_save_stores_the_exercise_title_not_its_id() -> None:
    """PracticeRecordCreate.exercise is a free-form display label — the log
    should read "Pitch glide", not an internal library id."""
    source = (STATIC_DIR / "practice.js").read_text()

    assert "exercise: exercise ? exercise.title : null" in source
    assert "exercise: state.exercise || null" not in source
