"""Tests for the preferences and UI catalog endpoints (/api/v1/preferences, /api/v1/ui-catalog)."""

from __future__ import annotations

import os

import pytest

from vocal_analyzer.web.preferences import (
    DisplayPrefs,
    Preferences,
    load_preferences,
    save_preferences,
)


def test_patch_preferences_persists_override(client, tmp_path, monkeypatch):
    path = tmp_path / "preferences.json"
    monkeypatch.setattr("vocal_analyzer.web.preferences.get_preferences_path", lambda: path)
    resp = client.patch(
        "/api/v1/preferences",
        json={"target_overrides": {"pitch": {"low": 145, "high": 175, "anchor": 160}}},
    )
    assert resp.status_code == 200
    assert resp.json()["target_overrides"]["pitch"]["high"] == 175.0
    assert load_preferences(path).target_overrides["pitch"].low == 145.0


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="needs POSIX permissions enforced")
def test_patch_preferences_on_unreadable_file_is_refused(client, tmp_path, monkeypatch):
    path = tmp_path / "preferences.json"
    path.write_text('{"target_overrides": {}}\n', encoding="utf-8")
    monkeypatch.setattr("vocal_analyzer.web.preferences.get_preferences_path", lambda: path)
    path.chmod(0o000)
    try:
        resp = client.patch(
            "/api/v1/preferences",
            json={"target_overrides": {"pitch": {"low": 145, "high": 175}}},
        )
    finally:
        path.chmod(0o644)

    assert resp.status_code == 500
    assert resp.json()["code"] == "preferences_save_failed"
    assert path.read_text(encoding="utf-8") == '{"target_overrides": {}}\n'


def test_get_preferences_with_invalid_utf8_returns_defaults(client, tmp_path, monkeypatch):
    path = tmp_path / "preferences.json"
    path.write_bytes(b'{"target_overrides": "\xff"}')
    monkeypatch.setattr("vocal_analyzer.web.preferences.get_preferences_path", lambda: path)

    resp = client.get("/api/v1/preferences")

    assert resp.status_code == 200
    assert resp.json()["target_overrides"] == {}


def test_patch_preferences_clears_override_with_null(client, tmp_path, monkeypatch):
    path = tmp_path / "preferences.json"
    monkeypatch.setattr("vocal_analyzer.web.preferences.get_preferences_path", lambda: path)
    client.patch(
        "/api/v1/preferences",
        json={"target_overrides": {"pitch": {"low": 145, "high": 175}}},
    )
    resp = client.patch("/api/v1/preferences", json={"target_overrides": {"pitch": None}})
    assert resp.status_code == 200
    assert "pitch" not in resp.json()["target_overrides"]


def test_patch_preferences_persists_surface_display_override(client, tmp_path, monkeypatch):
    path = tmp_path / "preferences.json"
    monkeypatch.setattr("vocal_analyzer.web.preferences.get_preferences_path", lambda: path)
    resp = client.patch(
        "/api/v1/preferences",
        json={"surface_display": {"studio": {"gender_coding": "off"}}},
    )
    assert resp.status_code == 200
    assert resp.json()["surface_display"]["studio"]["gender_coding"] == "off"
    assert load_preferences(path).surface_display["studio"].gender_coding == "off"


def test_patch_preferences_surface_display_merges_per_field(client, tmp_path, monkeypatch):
    """A PATCH that names one surface_display field must not reset the others:
    gender-coding writes (gender-prefs.ts) and feedback-mode writes
    (practice.ts) are independent controls that share the storage object."""

    path = tmp_path / "preferences.json"
    monkeypatch.setattr("vocal_analyzer.web.preferences.get_preferences_path", lambda: path)
    # Seed both fields on the practice surface.
    client.patch(
        "/api/v1/preferences",
        json={"surface_display": {"practice": {"gender_coding": "on", "feedback_mode": "blind"}}},
    )
    # A gender-coding-only patch keeps the stored feedback_mode…
    resp = client.patch(
        "/api/v1/preferences",
        json={"surface_display": {"practice": {"gender_coding": "inherit"}}},
    )
    assert resp.status_code == 200
    practice = resp.json()["surface_display"]["practice"]
    assert practice["gender_coding"] == "inherit"
    assert practice["feedback_mode"] == "blind"
    # …and a feedback-mode-only patch keeps the stored gender_coding.
    resp = client.patch(
        "/api/v1/preferences",
        json={"surface_display": {"practice": {"feedback_mode": "glance"}}},
    )
    practice = resp.json()["surface_display"]["practice"]
    assert practice["gender_coding"] == "inherit"
    assert practice["feedback_mode"] == "glance"
    stored = load_preferences(path).surface_display["practice"]
    assert stored.gender_coding == "inherit"
    assert stored.feedback_mode == "glance"


def test_patch_preferences_clears_surface_display_with_null(client, tmp_path, monkeypatch):
    path = tmp_path / "preferences.json"
    monkeypatch.setattr("vocal_analyzer.web.preferences.get_preferences_path", lambda: path)
    client.patch(
        "/api/v1/preferences",
        json={"surface_display": {"home": {"gender_coding": "on"}}},
    )
    resp = client.patch("/api/v1/preferences", json={"surface_display": {"home": None}})
    assert resp.status_code == 200
    assert "home" not in resp.json()["surface_display"]


def test_ui_catalog_endpoint_lists_surfaces(client):
    resp = client.get("/api/v1/ui/catalog")
    assert resp.status_code == 200
    body = resp.json()
    assert {s["surface"] for s in body["surfaces"]} == {"home", "studio", "practice"}
    assert any(f["key"] == "formant_dispersion" for f in body["fields"])


def test_patch_preferences_accepts_legal_layout(client, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.preferences.get_preferences_path",
        lambda: tmp_path / "preferences.json",
    )
    resp = client.patch(
        "/api/v1/preferences",
        json={
            "layout": {
                "studio": [
                    {"id": "transcript", "type": "transcript"},
                    {"id": "bay", "type": "patch_bay", "fields": ["formant_dispersion"]},
                ]
            }
        },
    )
    assert resp.status_code == 200
    assert resp.json()["layout"]["studio"][1]["type"] == "patch_bay"


def test_patch_preferences_persists_display(client, tmp_path, monkeypatch):
    path = tmp_path / "preferences.json"
    monkeypatch.setattr("vocal_analyzer.web.preferences.get_preferences_path", lambda: path)
    resp = client.patch(
        "/api/v1/preferences",
        json={"display": {"resonance_unit": "vtl_cm", "default_timeline_zoom": "full"}},
    )
    assert resp.status_code == 200
    assert resp.json()["display"]["resonance_unit"] == "vtl_cm"
    assert load_preferences(path).display.default_timeline_zoom == "full"


def test_patch_preferences_merges_display_per_field(client, tmp_path, monkeypatch):
    path = tmp_path / "preferences.json"
    save_preferences(
        Preferences(display=DisplayPrefs(resonance_unit="vtl_cm", default_timeline_zoom="full")),
        path,
    )
    monkeypatch.setattr("vocal_analyzer.web.preferences.get_preferences_path", lambda: path)

    resp = client.patch(
        "/api/v1/preferences",
        json={"display": {"resonance_unit": "dispersion_hz"}},
    )

    assert resp.status_code == 200
    assert resp.json()["display"] == {
        "resonance_unit": "dispersion_hz",
        "default_timeline_zoom": "full",
    }
    assert load_preferences(path).display.default_timeline_zoom == "full"


@pytest.mark.parametrize("field", ["resonance_unit", "default_timeline_zoom"])
def test_patch_preferences_rejects_explicit_null_display_field(
    client, tmp_path, monkeypatch, field
):
    monkeypatch.setattr(
        "vocal_analyzer.web.preferences.get_preferences_path",
        lambda: tmp_path / "preferences.json",
    )

    resp = client.patch("/api/v1/preferences", json={"display": {field: None}})

    assert resp.status_code == 422
    assert resp.json()["code"] == "validation_failed"


def test_get_preferences_keeps_complete_display_wire_shape(client, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.preferences.get_preferences_path",
        lambda: tmp_path / "preferences.json",
    )

    resp = client.get("/api/v1/preferences")

    assert resp.status_code == 200
    assert resp.json()["display"] == {
        "resonance_unit": "dispersion_hz",
        "default_timeline_zoom": "phrase",
    }


def test_patch_preferences_rejects_a_stale_entity_tag(client, tmp_path, monkeypatch):
    """Two tabs read the same preferences; the first PATCH wins and the second,
    still holding the first read's ETag, gets 409 and writes nothing."""

    path = tmp_path / "preferences.json"
    monkeypatch.setattr("vocal_analyzer.web.preferences.get_preferences_path", lambda: path)
    tab_a = client.get("/api/v1/preferences").headers["ETag"]
    tab_b = client.get("/api/v1/preferences").headers["ETag"]
    assert tab_a == tab_b

    first = client.patch(
        "/api/v1/preferences",
        json={"display": {"resonance_unit": "vtl_cm"}},
        headers={"If-Match": tab_a},
    )
    assert first.status_code == 200
    assert first.headers["ETag"] != tab_a

    stale = client.patch(
        "/api/v1/preferences",
        json={"display": {"default_timeline_zoom": "full"}},
        headers={"If-Match": tab_b},
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "preferences_conflict"
    stored = load_preferences(path).display
    assert (stored.resonance_unit, stored.default_timeline_zoom) == ("vtl_cm", "phrase")


def test_patch_preferences_accepts_the_entity_tag_of_its_own_write(client, tmp_path, monkeypatch):
    """The ETag a PATCH returns matches what GET returns next, so a tab can keep
    saving without reading in between."""
    monkeypatch.setattr(
        "vocal_analyzer.web.preferences.get_preferences_path",
        lambda: tmp_path / "preferences.json",
    )
    initial = client.get("/api/v1/preferences").headers["ETag"]
    first = client.patch(
        "/api/v1/preferences",
        json={"target_overrides": {"pitch": {"low": 145, "high": 175}}},
        headers={"If-Match": initial},
    )
    assert client.get("/api/v1/preferences").headers["ETag"] == first.headers["ETag"]

    second = client.patch(
        "/api/v1/preferences",
        json={"display": {"default_timeline_zoom": "full"}},
        headers={"If-Match": first.headers["ETag"]},
    )

    assert second.status_code == 200
    assert second.json()["target_overrides"]["pitch"] == {"low": 145.0, "high": 175.0}
    assert second.json()["display"]["default_timeline_zoom"] == "full"


def test_patch_preferences_without_if_match_merges_as_before(client, tmp_path, monkeypatch):
    path = tmp_path / "preferences.json"
    monkeypatch.setattr("vocal_analyzer.web.preferences.get_preferences_path", lambda: path)
    client.patch("/api/v1/preferences", json={"display": {"resonance_unit": "vtl_cm"}})

    resp = client.patch("/api/v1/preferences", json={"display": {"default_timeline_zoom": "full"}})

    assert resp.status_code == 200
    assert resp.json()["display"] == {"resonance_unit": "vtl_cm", "default_timeline_zoom": "full"}
