"""Behaviour coverage for the Studio detail pane (web/app/studio/studio.ts).

The pure helpers live in studio-logic.ts and are node-tested in
test_studio_logic_js.py. These tests render a take under jsdom and read the
reading's headline, hero scales and provenance, drive the Reference ranges
switch (a real dispatched click), the "Everything measured" card, the .reveal
entrance settling, and the resonance-unit preference.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from tests.test_web.studio_harness import REPO_ROOT, run_studio
from tests.test_web.test_app_js import _run_load_results_scenario

pytestmark = pytest.mark.xdist_group(name="studio_dom")

STATIC_DIR = Path("src/vocal_analyzer/web/static")

_RECORDING_QUALITY_REASONS = (
    "low_snr",
    "sample_rate_below_16khz",
    "clipping_detected",
    "high_f0_burg_instability",
)


def _report_with_warnings(tmp_path: Path, name: str, warnings: list[tuple[str, str | None]]):
    """Write the speech fixture report with its warning rows replaced by ``warnings``."""
    report = json.loads(
        (REPO_ROOT / "tests" / "fixtures" / "web" / "speech_report.json").read_text(
            encoding="utf-8"
        )
    )
    metrics = [m for m in report["metrics"] if m["category"] != "warning"]
    for index, (text, reason) in enumerate(warnings):
        metrics.append(
            {
                "key": f"warning_{index}",
                "label": "Measurement warning",
                "category": "warning",
                "value": None,
                "unit": "",
                "formatted_value": text,
                "tooltip": "",
                "extras": {"reason": reason} if reason else {},
            }
        )
    report["metrics"] = metrics
    path = tmp_path / f"{name}.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    return str(path)


_UNTAGGED_WARNING = "Voice-quality measures above 175 Hz are less reliable."


@pytest.fixture(scope="module")
def studio_runs(tmp_path_factory: pytest.TempPathFactory) -> dict:
    """Every Studio scenario whose input needs no audio, from one node process.

    The browser-report scenario renders reports analyzed from the function-scoped
    ``sine_200hz`` fixture, so its test runs the same harness on its own.
    """
    workdir = tmp_path_factory.mktemp("studio_dom")
    reports = {
        reason: _report_with_warnings(
            workdir, reason, [(f"Warning for {reason}.", reason), (_UNTAGGED_WARNING, None)]
        )
        for reason in _RECORDING_QUALITY_REASONS
    }
    reports["all"] = _report_with_warnings(
        workdir,
        "all",
        [(f"Warning for {reason}.", reason) for reason in _RECORDING_QUALITY_REASONS],
    )
    reports["untagged_only"] = _report_with_warnings(
        workdir, "untagged", [(_UNTAGGED_WARNING, None)]
    )
    reports["none"] = _report_with_warnings(workdir, "none", [])
    return run_studio(
        workdir,
        {
            "resonance": None,
            "readMore": None,
            "recordingQuality": reports,
            "lowConfidence": None,
            "measured": None,
            "reading": None,
        },
    )


def test_reading_headline_names_every_banded_metric_with_its_status(studio_runs: dict) -> None:
    """The headline names pitch inside, resonance near and expressiveness outside the demo bands.

    The take is 200 Hz against 165-255 Hz, 1315 Hz against 1175-1300 Hz (15 Hz over, within the
    1-semitone near margin) and 2.0 ST against 3.0-6.0 ST (1 ST under, past the 0.5 ST margin).
    """
    on = studio_runs["reading"]["viewOn"]

    assert on["title"] == "Harbour reading · 15 Oct · 0:24"
    assert on["headline"] == (
        "Your pitch sat inside your band; your resonance sat near your band, 15 Hz over; "
        "your expressiveness sat 1 ST under your band."
    )
    assert [(h["label"], h["value"], h["status"], h["edges"]) for h in on["heroes"]] == [
        ("Pitch", "200 Hz", "inside your band", ["165 Hz", "255 Hz"]),
        ("Resonance", "1315 Hz", "near your band, 15 Hz over", ["1175 Hz", "1300 Hz"]),
        ("Expressiveness", "2.0 ST", "1 ST under your band", ["3.0 ST", "6.0 ST"]),
    ]
    assert [h["explain"] for h in on["heroes"]] == [
        "Explain Median pitch",
        "Explain Formant dispersion",
        "Explain Expressiveness",
    ]
    assert on["editBands"] == "#settings"


def test_reference_ranges_switch_writes_the_studio_override_and_hides_the_overlay(
    studio_runs: dict,
) -> None:
    """With gender coding on, the provenance names the profile, pitch and resonance carry the
    masculine / androgynous / feminine underlay and the caption explains it. Turning the switch
    off writes Studio's override; the re-render names no profile, draws no underlay, drops the
    caption and keeps the focus on the switch. The headline and the user's bands stay."""
    out = studio_runs["reading"]
    on, off = out["viewOn"], out["viewOff"]

    assert on["provenance"] == "Bands from your feminine reference profile. Edit bands"
    assert on["switchChecked"] == "true"
    assert [h["underlay"] for h in on["heroes"]] == [
        ["masculine", "androgynous", "feminine"],
        ["masculine", "androgynous", "feminine"],
        [],
    ]
    assert on["caption"] == (
        "Reference ranges, shaded light to dark: masculine, androgynous, feminine. "
        "An overlay you turned on, not a verdict."
    )

    assert out["calls"] == [["studio", "off"]]
    assert off["provenance"] == "Bands from your reference profile. Edit bands"
    assert off["switchChecked"] == "false"
    assert [h["underlay"] for h in off["heroes"]] == [[], [], []]
    assert off["caption"] is None
    assert off["headline"] == on["headline"]
    assert [h["edges"] for h in off["heroes"]] == [h["edges"] for h in on["heroes"]]
    assert out["focusKept"] is True


def test_low_confidence_metric_reads_about_with_a_hollow_dot_and_its_reason(
    studio_runs: dict,
) -> None:
    """A metric the analyzer marks low confidence says "about", draws a hollow dot, carries the
    Lower confidence chip, and its Explain sheet lists the warning behind it."""
    out = studio_runs["lowConfidence"]

    assert out["status"] == "about 15 Hz under your band"
    assert out["dot"] == "low"
    assert out["chip"] == "Lower confidence"
    assert out["conditions"] == ["Only 2 seconds were voiced."]
    assert out["others"] == 1


def test_everything_measured_counts_the_take_and_opens_each_family(studio_runs: dict) -> None:
    """The card counts the take's cells per family; every family starts closed. A family button
    opens that family and moves to it, a re-render keeps it open, Show everything opens all of
    them and pressed again closes them."""
    out = studio_runs["measured"]

    assert out["title"] == "Everything measured"
    assert out["sentence"] == "5 measurements in three families."
    assert out["initial"]["open"] == []
    assert [b["text"] for b in out["initial"]["buttons"]] == [
        "Show everything",
        "Pitch 3",
        "Resonance 1",
        "Weight & quality 1",
    ]
    assert out["afterPitch"]["open"] == ["Pitch"]
    assert [b["expanded"] for b in out["afterPitch"]["buttons"]] == [
        "false",
        "true",
        "false",
        "false",
    ]
    assert out["scrolledTo"] == ["Pitch"]
    assert out["afterRerender"] == ["Pitch"]
    assert out["afterAll"]["open"] == ["Pitch", "Resonance", "Weight & quality"]
    assert [b["expanded"] for b in out["afterAll"]["buttons"]] == ["true"] * 4
    assert out["afterNone"] == []


def test_reveal_animation_settles_after_render(studio_runs: dict) -> None:
    """A rendered .reveal block drops the class after a timeout when animationend never fires,
    so no block stays translucent."""
    out = studio_runs["reading"]

    assert out["bayRevealsBeforeTimeout"] > 0
    assert out["revealsAfterTimeout"] == 0


def test_resonance_unit_pref_flips_the_headline_and_guards_the_rerender(
    studio_runs: dict,
) -> None:
    """studio.ts honors display.resonance_unit and guards its re-render.

    The resonance hero renders formant dispersion through settings-logic.ts:
    1200 Hz shows as 14.6 cm under vtl_cm. A live unit flip (a Settings display
    change, delivered via the shared prefs notification) re-renders the take
    so the headline swaps to 1200 Hz — but the lastResonanceUnit guard must
    stop the SAME shared notification (fired for unrelated prefs / gender flips)
    from looping or double-rendering: a same-unit notify leaves the rendered
    subtree untouched.
    """
    out = studio_runs["resonance"]

    # vtl_cm: 1200 Hz -> 17500/1200 = 14.6 cm (the derived display unit).
    assert "14.6" in out["initial"], "resonance headline did not render in cm under vtl_cm"
    assert "cm" in out["initial"]

    # The live flip re-rendered the headline back to the source-of-truth Hz.
    assert "1200" in out["afterFlip"], "unit flip did not re-render the headline in Hz"
    assert "14.6" not in out["afterFlip"], "the cm headline survived a flip to dispersion_hz"

    # The same-unit notify was guarded: the marked subtree was not rebuilt.
    assert out["markerSurvived"] is True, (
        "a same-unit prefs notification rebuilt Studio — the lastResonanceUnit "
        "guard is not short-circuiting the re-render"
    )


def test_metric_explanations_link_to_the_user_guide(studio_runs: dict) -> None:
    """Each Explain sheet ends with a Read more link to the metric's guide page.

    The links arrive after a take is on screen (application.getDocsLinks), and
    Studio re-renders the take with them. A metric the guide has no page for
    keeps its explanation without a link; the merged jitter / shimmer cell
    uses jitter's page.
    """
    cells = {cell["explain"]: cell for cell in studio_runs["readMore"]}

    pitch = cells["Explain Median pitch"]
    assert pitch["title"] == "Median pitch"
    assert pitch["text"] == "Median pitch explained."
    assert pitch["evidence"] == "Evidence: Externally anchored"
    assert pitch["lit"] == ["externally anchored"]
    assert pitch["closed"] is True
    assert pitch["focusBack"] is True
    assert pitch["links"] == [
        {"text": "Read more", "href": "/docs/pitch#median-f0", "target": "_blank"}
    ]
    assert cells["Explain Local jitter / local shimmer"]["links"] == [
        {
            "text": "Read more",
            "href": "/docs/voice-quality#perturbation-measures",
            "target": "_blank",
        }
    ]
    no_page = cells["Explain Pitch range"]
    assert no_page["text"] == "Pitch range explained."
    assert no_page["links"] == []


def test_studio_shows_only_recording_quality_warnings(studio_runs: dict) -> None:
    """Studio's recording-quality note lists each tagged warning and nothing else.

    Each of the four recording-quality reasons gets its own line at the top of
    the reading. A report whose only warning is untagged (here, voice quality above
    175 Hz) renders no note and keeps that warning off the page.
    """
    out = studio_runs["recordingQuality"]

    for reason in _RECORDING_QUALITY_REASONS:
        assert out[reason]["lines"] == [f"Warning for {reason}."]
        assert out[reason]["inReading"] is True
        assert _UNTAGGED_WARNING not in out[reason]["page"]
    assert out["all"]["lines"] == [
        f"Warning for {reason}." for reason in _RECORDING_QUALITY_REASONS
    ]
    for name in ("untagged_only", "none"):
        assert out[name]["lines"] is None
        assert _UNTAGGED_WARNING not in out[name]["page"]


def _browser_report(tmp_path: Path, sound, speaker_unavailable_reason: str) -> Path:
    """Analyze ``sound`` through the browser entry point with a speaker reference set."""
    spec = importlib.util.spec_from_file_location(
        "browser_entry", REPO_ROOT / "web" / "browser-runtime" / "browser_entry.py"
    )
    assert spec is not None and spec.loader is not None
    browser_entry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(browser_entry)
    audio = tmp_path / "take.wav"
    sound.scale_peak(0.5)
    sound.save(str(audio), "WAV")
    request = {
        "path": str(audio),
        "settings": {"speaker_reference": "me"},
        "config": {
            "goal_profile": "feminine_reference",
            "whisper_model": "base",
            "whisper_backend": "auto",
        },
        "preferences": {},
        "speakerUnavailableReason": speaker_unavailable_reason,
    }
    response = json.loads(
        browser_entry.analyze_json(json.dumps(request), lambda _: None, lambda: False)
    )
    report = tmp_path / f"{speaker_unavailable_reason}.json"
    report.write_text(json.dumps(response["report"]), encoding="utf-8")
    return report


def test_browser_report_lists_speaker_similarity_as_not_measured(
    tmp_path: Path, sine_200hz
) -> None:
    """A browser report without a speaker model lists similarity under Not measured.

    The browser build ships no speaker model (#630, #633), so a take analyzed
    with a speaker reference comes back ``model_not_installed``. Other
    unavailable reasons (here the native ``model_not_downloaded``) add no
    speaker-similarity line.
    """
    reports = {
        "browser": str(_browser_report(tmp_path, sine_200hz, "model_not_installed")),
        "native_reason": str(_browser_report(tmp_path, sine_200hz, "model_not_downloaded")),
    }
    out = run_studio(tmp_path, {"browserReports": reports})["browserReports"]

    assert "speaker_similarity" in out["browser"]
    assert "speaker_similarity" not in out["native_reason"]


@pytest.mark.requires_node
def test_browser_report_loads_without_a_transcription_warning(tmp_path: Path, sine_200hz) -> None:
    """The browser version has no transcription, so its reports must not warn about it (#641)."""
    report = json.loads(
        _browser_report(tmp_path, sine_200hz, "model_not_installed").read_text(encoding="utf-8")
    )

    result = _run_load_results_scenario(
        {
            "buildSummaryThrows": False,
            "transcriptStatus": report["transcript_status"],
            "transcript": report["transcript"],
        }
    )

    assert result["notices"] == [["missingParts", []]]
