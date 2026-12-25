"""Behavioral jsdom tests for first run (SETTINGS.md "First run").

``tests/web_golden/first_run.mjs`` boots the real app shell against a fake installed server
whose config has no goal profile chosen, drives each scenario's presses and reports what first
run and the page under it showed. One harness process runs every scenario for this module.

Skips locally without node + jsdom; fails loudly under CI (VOCAL_REQUIRE_GOLDEN).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.helpers.optional_dependencies import skip_or_fail

REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS = REPO_ROOT / "tests" / "web_golden" / "first_run.mjs"
HARNESS_NODE_MODULES = REPO_ROOT / "tests" / "web_golden" / "node_modules"
WORKER_URL_HOOKS = REPO_ROOT / "tests" / "web_golden" / "worker-url.mjs"

SCENARIOS = [
    "walk_through",
    "on_another_host",
    "skip_on_step_1",
    "skip_on_step_2",
    "skip_on_step_3",
    "skip_save_fails",
    "androgynous_step_2",
    "tracking_only",
    "practice_live",
    "analyze_a_recording",
    "open_the_sample",
    "sample_link",
    "profile_save_fails",
    "chosen",
    "legacy_default",
    "skipped_in_this_browser",
    "rerun_from_settings",
    "rerun_with_a_custom_band",
    "preferences_unreadable",
]

TRACKING_ONLY = {"goal_profile": "custom_tracking_only"}
FEMININE = {"goal_profile": "feminine_reference"}


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    message = None
    if shutil.which("node") is None:
        message = "node is required for the first-run DOM tests"
    elif not HARNESS_NODE_MODULES.exists():
        message = "tests/web_golden/node_modules is missing — run 'make web-golden-install'"
    if message is not None:
        skip_or_fail(message, flag="VOCAL_REQUIRE_GOLDEN")
    out_path = tmp_path_factory.mktemp("first_run") / "runs.json"
    proc = subprocess.run(
        [
            "node",
            "--import",
            "tsx",
            "--import",
            str(WORKER_URL_HOOKS),
            str(HARNESS),
            str(out_path),
            *SCENARIOS,
        ],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=180,
        check=False,
    )
    assert proc.returncode == 0, f"first_run harness failed:\n{proc.stdout}\n{proc.stderr}"
    out: dict[str, Any] = json.loads(out_path.read_text(encoding="utf-8"))
    for name, run in out.items():
        assert run["errors"] == [], f"the page reported an error in {name}: {run['errors']}"
    return out


def test_first_run_opens_full_screen_with_nothing_chosen(runs: dict[str, Any]) -> None:
    boot = runs["walk_through"]["boot"]
    assert boot["open"] and boot["hidesThePage"]
    assert boot["stepOf"] == "Step 1 of 4"
    assert boot["heading"] == "Choose a starting point"
    assert boot["headingFocused"]
    assert boot["topButtons"] == ["Skip setup"]
    assert boot["stepper"] == [
        "Choose a starting point, current step",
        "How your band reads, upcoming",
        "Privacy, upcoming",
        "Where to start, upcoming",
    ]
    assert [radio["checked"] for radio in boot["radios"]] == ["false", "false", "false", "false"]
    assert boot["footerNotes"] == ["Skipping starts you on tracking only, with no bands."]


def test_continue_says_why_it_is_disabled_until_a_choice(runs: dict[str, Any]) -> None:
    run = runs["walk_through"]
    assert run["boot"]["footer"] == [
        {"label": "Choose a starting point to continue", "disabled": True}
    ]
    assert run["chosen"]["footer"] == [{"label": "Continue", "disabled": False}]


def test_each_profile_names_its_starting_pitch_band(runs: dict[str, Any]) -> None:
    radios = runs["walk_through"]["boot"]["radios"]
    assert [(radio["label"], radio["caption"]) for radio in radios] == [
        ("Feminine reference", "Pitch band 165\u2013255 Hz to start."),
        ("Masculine reference", "Pitch band 90\u2013155 Hz to start."),
        ("Androgynous reference", "Pitch band 145\u2013175 Hz to start."),
        ("Tracking only", "No bands, just your numbers over time."),
    ]


def test_step_two_shows_two_recordings_against_the_chosen_band(runs: dict[str, Any]) -> None:
    step = runs["walk_through"]["step2"]
    assert step["heading"] == "How your band reads"
    assert step["headingFocused"]
    assert step["lead"] == [
        "Pitch, resonance and expressiveness each sit on a scale with your band on it. Here are "
        "two example recordings against your pitch band."
    ]
    # Feminine 165-255 Hz: the midpoint 210 Hz fills the band, 150 Hz draws the distance line.
    assert [(e["value"], e["fills"], e["distanceLine"]) for e in step["examples"]] == [
        ("210 Hz", True, False),
        ("150 Hz", False, True),
    ]
    assert step["exampleCaptions"] == [
        "Inside your band: the band fills in.",
        "15 Hz under your band: a line shows how far.",
    ]
    assert step["footer"] == [
        {"label": "Continue", "disabled": False},
        {"label": "Back", "disabled": False},
    ]


def test_step_two_follows_the_profile_chosen(runs: dict[str, Any]) -> None:
    step = runs["androgynous_step_2"]["end"]
    assert [e["value"] for e in step["examples"]] == ["160 Hz", "130 Hz"]


def test_tracking_only_reads_as_one_rail_and_dot(runs: dict[str, Any]) -> None:
    run = runs["tracking_only"]
    step = run["step2"]
    assert step["heading"] == "How your numbers read"
    assert [(e["value"], e["band"]) for e in step["examples"]] == [("180 Hz", False)]
    assert step["exampleCaptions"] == ["No band: the dot shows where a recording sits."]
    assert run["step4"]["configUpdates"] == [TRACKING_ONLY]
    assert run["step4"]["startChoices"][0] == [
        "Practice live",
        "Speak and watch your pitch move as you go. "
        "Uses your microphone; each take is kept in this browser until you save or discard it.",
    ]


def test_step_three_states_where_the_voice_stays(runs: dict[str, Any]) -> None:
    """On the computer that runs Vocal Analyzer, the voice stays on it."""
    step = runs["walk_through"]["step3"]
    assert step["heading"] == "Your voice stays on your computer"
    assert step["facts"] == [
        [
            "Privacy",
            "Vocal Analyzer runs on this computer. It measures and saves your voice here "
            "and sends it nowhere else.",
        ],
        ["Kept", "On this computer, in Vocal Analyzer's data folder, for your history"],
    ]
    assert step["guideLinks"] == [
        {
            "text": "Read more",
            "href": "/docs/privacy",
            "target": "_blank",
            "name": "Read more about where your voice goes in the user guide (opens in a new tab)",
        }
    ]
    assert step["configUpdates"] == []


def test_step_three_on_another_device_names_the_computer_the_voice_goes_to(
    runs: dict[str, Any],
) -> None:
    """Opened from another device, step 3 says the voice goes to the host that
    runs Vocal Analyzer and that this browser keeps a copy until Save or Discard."""
    step = runs["on_another_host"]["step3"]
    assert step["heading"] == "Your voice goes to the computer running Vocal Analyzer"
    assert step["facts"] == [
        [
            "Privacy",
            "Vocal Analyzer runs on studio-mac.tail1234.ts.net. This browser sends your voice "
            "to that computer, which measures and saves it. Until you save or discard a take, "
            "this browser also keeps a copy.",
        ],
        ["Kept", "On that computer, in Vocal Analyzer's data folder, for your history"],
    ]
    # The host and its full stop are one unit, so the name never breaks at its hyphen.
    assert step["factHosts"] == ["studio-mac.tail1234.ts.net."]


def test_leaving_step_three_saves_the_profile_and_marks_it_chosen(runs: dict[str, Any]) -> None:
    step = runs["walk_through"]["step4"]
    assert step["configUpdates"] == [FEMININE]
    assert step["heading"] == "Where would you like to start?"
    assert step["headingFocused"]
    assert step["topButtons"] == []
    assert [choice[0] for choice in step["startChoices"]] == [
        "Practice live",
        "Analyze a recording",
        "Open sample recording",
    ]
    assert step["bodyNotes"] == []
    assert step["footer"] == [
        {"label": "Back", "disabled": False},
        {"label": "Go to Practice instead", "disabled": False},
    ]


def test_back_returns_to_the_previous_step(runs: dict[str, Any]) -> None:
    back = runs["walk_through"]["back"]
    assert back["stepOf"] == "Step 3 of 4"
    assert back["headingFocused"]


def test_go_to_practice_instead_closes_first_run(runs: dict[str, Any]) -> None:
    end = runs["walk_through"]["end"]
    assert not end["open"] and not end["hidesThePage"]
    assert end["hash"] == "#practice"


def test_a_failed_profile_save_stays_on_step_three_and_says_so(runs: dict[str, Any]) -> None:
    end = runs["profile_save_fails"]["end"]
    assert end["stepOf"] == "Step 3 of 4"
    assert end["status"] == (
        "Didn't save.RetryFeminine reference is not saved yet; you are on tracking only."
    )


@pytest.mark.parametrize("scenario", ["skip_on_step_1", "skip_on_step_2", "skip_on_step_3"])
def test_skip_saves_tracking_only_and_opens_practice(runs: dict[str, Any], scenario: str) -> None:
    run = runs[scenario]
    end = run["end"]
    assert not end["open"] and not end["hidesThePage"]
    assert end["configUpdates"] == [TRACKING_ONLY]
    assert end["hash"] == "#practice"
    assert end["skippedHere"] == "skipped"


def test_skip_whose_save_fails_still_lands_on_practice(runs: dict[str, Any]) -> None:
    end = runs["skip_save_fails"]["end"]
    assert not end["open"]
    assert end["skippedHere"] == "skipped"
    assert end["hash"] == "#practice"


def test_practice_live_opens_practice_without_recordings(runs: dict[str, Any]) -> None:
    end = runs["practice_live"]["end"]
    assert not end["open"]
    assert end["hash"] == "#practice"
    assert end["uploadPresses"] == 0


def test_analyze_a_recording_opens_recordings_and_its_upload_picker(runs: dict[str, Any]) -> None:
    end = runs["analyze_a_recording"]["end"]
    assert not end["open"]
    assert end["hash"] == "#recordings"
    assert end["uploadPresses"] == 1


@pytest.mark.parametrize("scenario", ["open_the_sample", "sample_link"])
def test_the_sample_opens_its_reading_against_the_feminine_reference(
    runs: dict[str, Any], scenario: str
) -> None:
    end = runs[scenario]["end"]
    assert not end["open"] and not end["hidesThePage"]
    assert end["hash"] == "#recordings/sample"
    assert end["reading"] == "Sample recording"
    assert end["provenance"] == "Bands from the feminine reference."
    assert end["heroBands"] == [True, True, True]
    assert end["readingActions"] == ["Compare", "All measurements"]
    assert end["libraryRows"] == ["Sample recording"]


def test_the_sample_link_leaves_the_profile_unchosen(runs: dict[str, Any]) -> None:
    assert runs["sample_link"]["end"]["configUpdates"] == []
    assert runs["open_the_sample"]["end"]["configUpdates"] == [FEMININE]


@pytest.mark.parametrize("scenario", ["chosen", "legacy_default", "skipped_in_this_browser"])
def test_first_run_does_not_open(runs: dict[str, Any], scenario: str) -> None:
    end = runs[scenario]["end"]
    assert not end["open"] and not end["hidesThePage"]
    assert end["configUpdates"] == []


def test_the_goal_notice_names_the_goal_and_not_the_bands_in_effect(runs: dict[str, Any]) -> None:
    # A custom band stays in effect, so the notice cannot say what recordings are read against.
    notice = runs["legacy_default"]["end"]["goalNotice"]
    assert notice == "Your goal is still the feminine reference, the old default."


def test_settings_reopens_first_run_with_the_saved_profile_chosen(runs: dict[str, Any]) -> None:
    run = runs["rerun_from_settings"]
    opened = run["opened"]
    assert opened["open"]
    checked = [radio["checked"] for radio in opened["radios"]]
    assert checked == ["true", "false", "false", "false"]
    assert opened["footer"] == [{"label": "Continue", "disabled": False}]
    assert opened["footerNotes"] == ["Skipping keeps your profile as it is."]
    end = run["end"]
    assert not end["open"]
    assert end["hash"] == "#settings"
    assert end["configUpdates"] == []


def test_a_saved_custom_band_is_the_band_setup_shows(runs: dict[str, Any]) -> None:
    # The custom 180-220 Hz band stays in effect whichever reference profile is chosen.
    run = runs["rerun_with_a_custom_band"]
    assert [radio["caption"] for radio in run["opened"]["radios"]] == [
        "Your custom pitch band, 180\u2013220 Hz, stays.",
        "Your custom pitch band, 180\u2013220 Hz, stays.",
        "Your custom pitch band, 180\u2013220 Hz, stays.",
        "No bands, just your numbers over time.",
    ]
    assert [example["value"] for example in run["step2"]["examples"]] == ["200 Hz", "165 Hz"]
    assert "masculine reference" not in run["step2"]["lead"][0]


def test_setup_opens_for_a_new_person_when_the_preferences_cannot_be_read(
    runs: dict[str, Any],
) -> None:
    boot = runs["preferences_unreadable"]["boot"]
    assert boot["heading"] == "Choose a starting point"
    assert boot["radios"][0]["caption"] == "Pitch band 165\u2013255 Hz to start."
