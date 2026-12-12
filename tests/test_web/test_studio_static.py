"""Behavior coverage for the Studio detail pane (web/app/studio/studio.ts).

The pure helpers live in studio-logic.ts and are node-tested in
test_studio_logic_js.py. These tests render a take under jsdom and read the
reading's headline, hero scales and provenance, open and leave All measurements,
and the resonance-unit preference.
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
    on = studio_runs["reading"]["view"]

    assert on["title"] == "Harbour reading Oct 15 0:24"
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
        "Explain pitch",
        "Explain resonance",
        "Explain expressiveness",
    ]
    assert on["provenance"] == "Bands from your reference profile. Edit bands"
    assert on["editBands"] == "#settings"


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


def test_all_measurements_opens_in_place_and_back_returns_to_the_reading(
    studio_runs: dict,
) -> None:
    """The reading's All measurements button shows the page in the reading's place with its
    title focused and the phone header's Back set; the banded metrics lead their families as
    scales and the rest are rows of name and value. The page's Back leaves through the history
    entry the page added, scrolls the reading back to where it was and refocuses the button; a
    hash change closes the page without scrolling."""
    out = studio_runs["measured"]

    assert out["before"]["hidden"] is True
    assert out["before"]["dashboard"] is False
    opened = out["opened"]
    assert opened["hidden"] is False
    assert opened["dashboard"] is True
    assert opened["history"] == out["before"]["history"] + 1
    assert opened["title"] == "All measurements"
    assert opened["back"] == "Morning take"
    assert opened["focused"] is True
    assert opened["families"] == [
        {
            "name": "Pitch",
            "scales": ["f0", "pitch_expressiveness"],
            "rows": [["Pitch range", "9 ST"]],
        },
        {"name": "Resonance", "scales": ["formant_dispersion"], "rows": []},
        {"name": "Weight & quality", "scales": [], "rows": [["HNR", "18 dB"]]},
    ]
    assert out["closed"]["hidden"] is True
    assert out["closed"]["dashboard"] is False
    assert out["closed"]["focusBack"] is True
    assert out["afterHash"]["hidden"] is True
    assert out["headers"][1] == "Morning take"
    assert out["scrolls"] == [0, 640, 0]


def test_resonance_unit_pref_flips_the_headline_and_guards_the_rerender(
    studio_runs: dict,
) -> None:
    """studio.ts honors display.resonance_unit and guards its re-render.

    The resonance hero renders formant dispersion through settings-logic.ts:
    1200 Hz shows as 14.6 cm under vtl_cm. A live unit flip (a Settings display
    change, delivered via the shared prefs notification) re-renders the take
    so the headline swaps to 1200 Hz — but the lastResonanceUnit guard must
    stop the SAME shared notification (fired for unrelated prefs)
    from looping or double-rendering: a same-unit notify leaves the rendered
    subtree untouched.
    """
    out = studio_runs["resonance"]

    # 17500 / 1200 = 14.6 cm. The 1000 and 1100 Hz edges convert to 17.5 and 15.9 cm.
    assert "14.6 cm" in out["initial"]
    assert "1.3 cm under your band" in out["initial"]
    assert out["edges"] == ["17.5 cm", "15.9 cm"]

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

    pitch = cells["Explain pitch"]
    assert pitch["title"] == "Pitch"
    # The saved report says "Median pitch explained."; a banded metric reads this version's words.
    assert pitch["text"] == (
        "How high or low your voice sits, as the middle of your speaking pitch across a recording."
    )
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


def test_saved_length_uses_the_current_label_and_explanation(studio_runs: dict) -> None:
    length = next(
        cell
        for cell in studio_runs["readMore"]
        if cell["explain"] == "Explain Apparent tract length"
    )
    assert length["cell"] == ["Apparent tract length", "17.50 cm", "Derived from dispersion"]
    assert length["title"] == "Apparent tract length"
    assert "idealized tube with the same formant spacing" in length["text"]
    assert length["links"] == [
        {"text": "Read more", "href": "/docs/resonance#apparent-tract-length", "target": "_blank"}
    ]


def test_rating_cell_shows_its_value_and_its_sheet_says_what_it_is(studio_runs: dict) -> None:
    """The voice-quality rating's cell is its label and value with no caption under it
    (STUDIO.md revision 2); the explain sheet carries the explanation and the evidence
    tier's plain sentence."""
    cells = {cell["explain"]: cell for cell in studio_runs["readMore"]}

    rating = cells["Explain Voice-quality perception (PVQD)"]
    assert rating["cell"] == ["Voice quality, estimated", "severity 23.4 / 100"]
    assert rating["text"] == (
        "Voice-quality perception (PVQD) explained. Typically off by about 9 points."
    )
    assert rating["evidence"] == "Evidence: Externally validated perception"
    assert rating["evidenceSentence"] == (
        "A predicted listener rating, checked against expert ratings of recorded voices."
    )
    pitch = cells["Explain pitch"]
    assert pitch["evidenceSentence"] == (
        "Compared with reference measurements from outside the project."
    )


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
    sound.scale_peak(0.5)
    request = {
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
        browser_entry.analyze_json(
            json.dumps(request),
            sound.values[0],
            sound.sampling_frequency,
            lambda _: None,
            lambda: False,
        )
    )
    report = tmp_path / f"{speaker_unavailable_reason}.json"
    report.write_text(json.dumps(response["report"]), encoding="utf-8")
    return report


@pytest.mark.live_python
def test_browser_report_lists_speaker_similarity_as_not_measured(
    tmp_path: Path, sine_200hz
) -> None:
    """A browser report without a speaker model lists similarity under Not measured.

    The browser build ships no speaker model, so a take analyzed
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
@pytest.mark.live_python
def test_browser_report_loads_without_a_transcription_warning(tmp_path: Path, sine_200hz) -> None:
    """The browser version has no transcription, so its reports must not warn about it."""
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
