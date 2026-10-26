"""Behaviour coverage for the Studio detail pane (web/app/studio/studio.ts).

The pure helpers live in studio-logic.ts and are node-tested in
test_studio_logic_js.py. These tests render a take under jsdom and drive the
gender-coding pill (a real dispatched click, since studio's old local el()
once dropped the handler), the perception spectrum it gates, the .reveal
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
        {"resonance": None, "readMore": None, "recordingQuality": reports, "pill": None},
    )


def test_gender_pill_click_writes_the_studio_surface_override(studio_runs: dict) -> None:
    """Clicking the pill must fire toggleGenderCoding → setSurface('studio', …).

    This was a latent bug: studio's old local el() had no ``on`` branch, so the
    pill (a role="switch" with full ARIA, mirroring Home's working equivalent)
    silently dropped its click handler and was inert. The shared el() wired
    it live — this drives a real jsdom click to pin that behavior, including
    the subscription re-render flipping the pill to its new state.
    """
    out = studio_runs["pill"]

    # Rendered on: the switch reflects the effective flag.
    assert out["before"]["checked"] == "true"
    assert "on" in out["before"]["text"]

    # The click reached the handler and wrote THIS page's override.
    assert out["calls"] == [["studio", "off"]]

    # The prefs notify re-rendered the take with the pill flipped off.
    assert out["after"] is not None
    assert out["after"]["checked"] == "false"
    assert "off" in out["after"]["text"]


def test_perception_spectrum_honors_the_gender_coding_toggle(studio_runs: dict) -> None:
    """Gender coding off means raw values and the user's own target band
    only: the masculine/androgynous/feminine spectrum rows disappear and the
    footnote says where the target band still shows."""
    out = studio_runs["pill"]

    assert out["viewOn"]["spectrumTracks"] == 2
    assert "Reference overlay, not a verdict" in out["viewOn"]["text"]
    assert out["viewOff"]["spectrumTracks"] == 0
    assert (
        "Reference bands hidden — your own target band still shows on the meters below."
        in out["viewOff"]["text"]
    )


def test_reveal_animation_settles_after_render(studio_runs: dict) -> None:
    """A rendered .reveal block drops the class on animationend, and after a
    timeout when the event never fires, so no block stays translucent."""
    out = studio_runs["pill"]

    assert out["topRevealsBeforeAnimationEnd"] > 0
    assert out["topRevealsAfterAnimationEnd"] == 0
    assert out["bayRevealsBeforeTimeout"] > 0
    assert out["revealsAfterTimeout"] == 0


def test_resonance_unit_pref_flips_the_headline_and_guards_the_rerender(
    studio_runs: dict,
) -> None:
    """studio.ts honors display.resonance_unit and guards its re-render.

    keyNumber renders the formant-dispersion headline through settings-logic.ts:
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

    Each of the four recording-quality reasons gets its own line in the verdict
    block. A report whose only warning is untagged (here, voice quality above
    175 Hz) renders no note and keeps that warning off the page.
    """
    out = studio_runs["recordingQuality"]

    for reason in _RECORDING_QUALITY_REASONS:
        assert out[reason]["lines"] == [f"Warning for {reason}."]
        assert out[reason]["inVerdict"] is True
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

    assert result["statusMessages"] == []
