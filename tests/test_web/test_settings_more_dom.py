"""Behaviour coverage for Settings' More settings (web/app/settings.ts, components/summary-row.ts).

These tests boot settings.ts under jsdom with a stubbed application, as a desktop (jsdom has no
matchMedia) or as a phone (a stubbed matchMedia), and read the desktop index, the sections, the
Summary rows' sentences and the Help, Privacy and Benchmarks rows for each build.
"""

from __future__ import annotations

import pytest

from tests.test_web.settings_harness import TRANSCRIPTION_MLX_MISSING, render_settings

pytestmark = pytest.mark.xdist_group(name="settings_dom")

_NONE = {"transcription": {"faster_whisper": False, "mlx": False}}

_SCENARIOS = {
    "desktop_server": {"capabilities": TRANSCRIPTION_MLX_MISSING},
    "desktop_browser": {"environment": "browser", "capabilities": _NONE},
    "phone_server": {
        "phone": True,
        "capabilities": TRANSCRIPTION_MLX_MISSING,
        "steps": [
            {"snap": "closed"},
            {"open": "Analysis defaults", "snap": "opened"},
            {"open": "Analysis defaults"},
        ],
    },
    "phone_changed": {
        "phone": True,
        "capabilities": TRANSCRIPTION_MLX_MISSING,
        "resonance_unit": "vtl_cm",
        "analysis_settings": {
            "pitch_floor": 90.0,
            "pitch_ceiling": 450.0,
            "formant_mode": "whole",
            "sibilant_method": "off",
        },
        "layout": {"practice": [{"type": "log"}]},
        "steps": [
            {"snap": "loaded"},
            {"open": "Layout and setup"},
            {"press": "Reset all layouts"},
        ],
    },
    "phone_browser_device": {
        "phone": True,
        "environment": "browser",
        "capabilities": _NONE,
        "device": {"grant": True},
        "steps": [{"snap": "loaded"}],
    },
    "phone_browser_offline": {
        "phone": True,
        "environment": "browser",
        "capabilities": _NONE,
        "steps": [{"offline": True}],
    },
}


@pytest.fixture(scope="module")
def more() -> dict[str, dict]:
    return render_settings(_SCENARIOS)


def test_the_desktop_index_lists_the_sections_each_build_has(more: dict[str, dict]) -> None:
    assert more["desktop_server"]["index"] == [
        "Profile and bands",
        "Display",
        "Analysis defaults",
        "Remote access",
        "Layout and setup",
        "Help",
        "Privacy",
        "Benchmarks",
    ]
    assert more["desktop_browser"]["index"] == [
        "Profile and bands",
        "Display",
        "Analysis defaults",
        "Storage and backup",
        "Analysis runtime",
        "Layout and setup",
        "Help",
        "Privacy",
    ]
    assert more["desktop_server"]["guideLinks"] == [
        ["Help", "/docs/"],
        ["Privacy", "/docs/privacy"],
    ]


def test_on_a_desktop_every_section_is_open_under_a_plain_heading(more: dict[str, dict]) -> None:
    sections = more["desktop_browser"]["sections"]
    assert [s["title"] for s in sections] == [
        "Display",
        "Analysis defaults",
        "Storage and backup",
        "Analysis runtime",
        "Layout and setup",
    ]
    assert {(s["heading"], s["bodyHidden"]) for s in sections} == {("plain", False)}
    assert more["desktop_browser"]["loadingShown"] is False
    assert more["desktop_browser"]["trailingLinks"] == []


def test_on_a_phone_each_section_opens_in_place_from_its_summary_row(
    more: dict[str, dict],
) -> None:
    rendered = more["phone_server"]
    closed = rendered["snaps"]["closed"]["summaries"]
    assert closed == {
        "Display": "Resonance in Hz.",
        "Analysis defaults": "Standard for new recordings.",
        "Storage and backup": "Checking storage use…",
        "Analysis runtime": "Checking the downloaded packages…",
        "Remote access": "This server needs no key.",
        "Layout and setup": "Every page uses its standard layout.",
        "Help": "Recording tips, what each measurement means, and your data.",
        "Privacy": (
            "Where your recordings are kept, what the app downloads, and who can open them."
        ),
        "Benchmarks": (
            "How the analyzer's measurements compare with recordings whose values are known."
        ),
    }
    assert [s["title"] for s in rendered["sections"]] == [
        "Display",
        "Analysis defaults",
        "Remote access",
        "Layout and setup",
    ]
    assert {(s["heading"], s["expanded"], s["bodyHidden"]) for s in rendered["sections"]} == {
        ("row", "false", True)
    }
    assert rendered["trailingLinks"] == ["Help", "Privacy", "Benchmarks"]


def test_an_opened_row_shows_its_section_and_pressing_it_again_closes_it(
    more: dict[str, dict],
) -> None:
    rendered = more["phone_server"]
    opened = {s["title"]: s for s in rendered["snaps"]["opened"]["sections"]}
    assert opened["Analysis defaults"] == {
        "title": "Analysis defaults",
        "heading": "row",
        "expanded": "true",
        "bodyHidden": False,
    }
    assert opened["Display"]["bodyHidden"] is True
    final = {s["title"]: s for s in rendered["sections"]}
    assert final["Analysis defaults"]["expanded"] == "false"
    assert final["Analysis defaults"]["bodyHidden"] is True


def test_the_summaries_name_changed_values_and_follow_a_layout_reset(
    more: dict[str, dict],
) -> None:
    rendered = more["phone_changed"]
    loaded = rendered["snaps"]["loaded"]["summaries"]
    assert loaded["Display"] == "Resonance in cm."
    assert loaded["Analysis defaults"] == (
        "Pitch range 90\u2013450 Hz. Formant mode Whole recording. Sibilant analysis Off."
    )
    assert loaded["Layout and setup"] == "Practice uses your own order."
    assert rendered["summaries"]["Layout and setup"] == "Every page uses its standard layout."


def test_the_browser_summaries_name_storage_use_and_the_runtime(more: dict[str, dict]) -> None:
    rendered = more["phone_browser_device"]
    loaded = rendered["snaps"]["loaded"]["summaries"]
    assert loaded["Storage and backup"] == (
        "42 MB used. Not yet protected from clean-up. 2 stored files without an entry."
    )
    assert loaded["Analysis runtime"] == "Downloaded, 25 MB on this device."
    assert rendered["trailingLinks"] == ["Help", "Privacy"]
    # The device steps then deleted the stray files and removed the runtime; the last storage
    # reading, after the import, is best-effort again.
    assert rendered["summaries"]["Storage and backup"] == (
        "42 MB used. Not yet protected from clean-up."
    )
    assert rendered["summaries"]["Analysis runtime"] == (
        "Not downloaded yet; it downloads the first time you analyze."
    )


def test_offline_the_help_and_privacy_rows_say_the_guide_waits_for_a_connection(
    more: dict[str, dict],
) -> None:
    summaries = more["phone_browser_offline"]["summaries"]
    assert summaries["Help"] == "The user guide opens once you're back online."
    assert summaries["Privacy"] == "The user guide opens once you're back online."
