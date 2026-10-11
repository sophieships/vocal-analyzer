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
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_web.test_app_js import _run_load_results_scenario

pytestmark = pytest.mark.xdist_group(name="studio_dom")

STATIC_DIR = Path("src/vocal_analyzer/web/static")

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_GOLDEN_NODE_MODULES = REPO_ROOT / "tests" / "web_golden" / "node_modules"
WORKER_URL_HOOKS = REPO_ROOT / "tests" / "web_golden" / "worker-url.mjs"


def _require_dom_runtime() -> None:
    """Require node + jsdom; skip locally, fail loudly under CI.

    Mirrors test_settings_static.py: locally the test skips cleanly when the
    contributor has not run ``make web-golden-install``; CI sets
    ``VOCAL_REQUIRE_GOLDEN=1`` so a missing runtime fails instead of silently
    passing.
    """
    require_failure = os.environ.get("VOCAL_REQUIRE_GOLDEN") == "1"

    def _skip_or_fail(message: str) -> None:
        if require_failure:
            raise AssertionError(
                f"VOCAL_REQUIRE_GOLDEN=1 but {message}. CI must install node and "
                "run 'make web-golden-install' before pytest."
            )
        pytest.skip(message)

    if shutil.which("node") is None:
        _skip_or_fail("node is required for the Studio gender-pill DOM test")
    if not (WEB_GOLDEN_NODE_MODULES / "jsdom").exists():
        _skip_or_fail(
            "tests/web_golden/node_modules/jsdom is missing — "
            "run 'make web-golden-install' to install jsdom"
        )


# Runs named Studio scenarios in one node process and prints {scenario: result}.
# Each scenario gets a fresh jsdom window and fresh copies of the web/app modules
# (their require.cache entries are dropped), so studio.ts's subscriptions, last
# rendered take and docs links, and the prefs stubs a scenario installs, never
# leak into the next one. A scenario installs its stubs before loading studio.ts,
# which subscribes to prefs and gender-prefs at load. The window is closed after
# each scenario. argv[2] maps the scenarios to run to their input.
_STUDIO_HARNESS = r"""
const { JSDOM } = require('jsdom');
const fs = require('fs');
const path = require('path');

const appDir = path.resolve('web/app');
const inputs = JSON.parse(process.argv[2]);

function freshWindow() {
  for (const key of Object.keys(require.cache)) {
    if (key.startsWith(appDir + path.sep)) delete require.cache[key];
  }
  const dom = new JSDOM(
    '<!doctype html><html><body>'
      + '<div id="studio-top"></div><div id="studio-bays"></div>'
      + '<div id="vowel-charts-grid">'
      + '<div id="vowel-space-panel" hidden><div id="vowel-space-host"></div></div>'
      + '<div id="vowel-bars-panel" hidden><div id="vowel-bars-host"></div></div>'
      + '</div>'
      + '</body></html>',
    { url: 'http://localhost/#analyze', runScripts: 'dangerously', pretendToBeVisual: true },
  );
  const { window } = dom;
  Object.assign(globalThis, {window, document: window.document,
    getComputedStyle: window.getComputedStyle.bind(window), DOMParser: window.DOMParser});
  return window;
}

const load = (name) => require(path.join(appDir, name));

// Gender coding held on and unchanging, so it never triggers its own re-render.
function genderCodingOn() {
  Object.assign(load('gender-prefs.ts').genderPrefs,
    { effective: () => true, subscribe: () => () => {} });
}

const metric = (key, label, value, unit) => ({
  key, label, category: 'primary', value, unit,
  formatted_value: value + ' ' + unit, classification: 'feminine',
  tooltip: '', extras: {},
});

// Renders each named report and records what the caller's probe reads from the page.
function renderReports(window, reports, probe) {
  genderCodingOn();
  const {studio} = load('studio/studio.ts');
  const out = {};
  for (const [name, reportPath] of Object.entries(reports)) {
    studio.render(JSON.parse(fs.readFileSync(reportPath, 'utf-8')));
    out[name] = probe(window.document);
  }
  return out;
}

const SCENARIOS = {
  // Flips the resonance-unit pref and fires the prefs subscriber, then fires it
  // again with the SAME unit, reporting the headline text at each step and
  // whether a guard marker survived the same-unit notify (the lastResonanceUnit
  // guard short-circuits the re-render).
  resonance(window) {
    const {prefs} = load('prefs.ts');
    const prefState = { unit: 'vtl_cm' };
    const prefsSubs = [];
    Object.assign(prefs, {
      get: () => ({ display: { resonance_unit: prefState.unit } }),
      subscribe: (fn) => { prefsSubs.push(fn); return () => {}; },
    });
    const firePrefs = () => prefsSubs.slice().forEach((fn) => fn());
    genderCodingOn();
    const {studio} = load('studio/studio.ts');

    studio.render({
      metrics: [
        metric('f0', 'Median pitch', 200, 'Hz'),
        metric('formant_dispersion', 'Formant dispersion', 1200, 'Hz'),
      ],
      ranges: {},
      targets: {},
    });
    const top = window.document.getElementById('studio-top');
    const initial = top.textContent;

    prefState.unit = 'dispersion_hz';
    firePrefs();
    const afterFlip = top.textContent;

    // A regression that dropped the guard would rebuild and wipe the marker (and
    // loop on every unrelated prefs notification).
    top.firstElementChild.setAttribute('data-guard-marker', 'kept');
    firePrefs();
    const markerSurvived = !!top.querySelector('[data-guard-marker="kept"]');
    return { initial, afterFlip, markerSurvived };
  },

  // Renders a take whose metrics all carry an explanation, hands Studio the user
  // guide's links and opens each info button; reports each patch-bay cell's
  // explanation text and links.
  readMore(window) {
    genderCodingOn();
    const {studio} = load('studio/studio.ts');
    const explained = (key, label, family) => ({
      key, label, family, category: 'secondary', value: 1, unit: 'Hz',
      formatted_value: '1 Hz', tooltip: label + ' explained.', extras: {},
    });
    studio.render({
      metrics: [
        explained('f0', 'Median pitch', 'Pitch'),
        explained('pitch_range', 'Pitch range', 'Pitch'),
        explained('jitter_local', 'Local jitter', 'Weight & quality'),
        explained('shimmer_local', 'Local shimmer', 'Weight & quality'),
      ],
      ranges: {},
      targets: {},
    });
    studio.setDocsLinks({
      f0: '/docs/pitch#median-f0',
      jitter_local: '/docs/voice-quality#perturbation-measures',
    });
    return [...window.document.querySelectorAll('#studio-bays .cell')].map((cell) => {
      const info = cell.querySelector('button.info-btn');
      info.dispatchEvent(new window.MouseEvent('click', { bubbles: true }));
      const help = cell.querySelector('.cell-help');
      return {
        explain: info.getAttribute('aria-label'),
        shown: !help.hidden,
        text: help.textContent,
        links: [...help.querySelectorAll('a')].map((a) => ({
          text: a.textContent, href: a.getAttribute('href'), target: a.getAttribute('target'),
        })),
      };
    });
  },

  // The metrics each report lists under Not measured.
  browserReports(window, reports) {
    return renderReports(window, reports, (doc) => [...doc.querySelectorAll(
      '#studio-bays [data-block="not_measured"] li[data-metric]',
    )].map((item) => item.dataset.metric));
  },

  // The lines of each report's recording-quality note (null when Studio renders
  // none) and whether the verdict block holds that note.
  recordingQuality(window, reports) {
    return renderReports(window, reports, (doc) => {
      const note = doc.querySelector('[data-block="recording_quality"]');
      return {
        lines: note ? Array.from(note.querySelectorAll('li'), (li) => li.textContent) : null,
        inVerdict: !!doc.querySelector('[data-block="verdict"] [data-block="recording_quality"]'),
        page: doc.body.textContent,
      };
    });
  },

  // Renders a take with a recording genderPrefs stub, clicks the gender-coding
  // pill, and reports the setSurface(surface, mode) call, the pill's state after
  // the subscription re-render, and how the .reveal blocks settle. Runs last:
  // its wait for the reveal timeout also covers the timeouts earlier scenarios
  // left on their closed windows.
  pill(window) {
    const {genderPrefs} = load('gender-prefs.ts');
    // effective() serves the current flag; setSurface() records the write, flips
    // the flag and notifies (the optimistic-update contract of gender-prefs.ts).
    const state = { on: true };
    const calls = [];
    const subscribers = [];
    Object.assign(genderPrefs, {
      effective: () => state.on,
      setSurface: (surface, mode) => {
        calls.push([surface, mode]);
        state.on = mode === 'on';
        subscribers.forEach((fn) => fn());
        return Promise.resolve();
      },
      subscribe: (fn) => subscribers.push(fn),
    });
    const {studio} = load('studio/studio.ts');

    studio.render({
      metrics: [
        metric('f0', 'Median pitch', 200, 'Hz'),
        metric('formant_dispersion', 'Formant dispersion', 1200, 'Hz'),
      ],
      ranges: {
        pitch: {masculine: {low: 85, high: 145}, androgynous: {low: 145, high: 175},
          feminine: {low: 175, high: 255}},
        formant_dispersion: {masculine: {low: 950, high: 1080},
          androgynous: {low: 1080, high: 1160}, feminine: {low: 1160, high: 1300}},
      },
      targets: {},
    });

    const doc = window.document;
    const view = () => ({
      spectrumTracks: doc.querySelectorAll('#studio-top .spec').length,
      text: doc.getElementById('studio-top').textContent,
    });
    const reveals = (id) => doc.querySelectorAll('#' + id + ' .reveal').length;
    const topRevealsBeforeAnimationEnd = reveals('studio-top');
    doc.querySelectorAll('#studio-top .reveal').forEach((node) => {
      node.dispatchEvent(new window.Event('animationend'));
    });
    const topRevealsAfterAnimationEnd = reveals('studio-top');
    const bayRevealsBeforeTimeout = reveals('studio-bays');
    const viewOn = view();

    const pillOn = doc.querySelector('#studio-top button[role="switch"]');
    if (!pillOn) throw new Error('gender-coding pill not rendered');
    const before = { checked: pillOn.getAttribute('aria-checked'), text: pillOn.textContent };
    pillOn.dispatchEvent(new window.MouseEvent('click', { bubbles: true }));
    const pillAfter = doc.querySelector('#studio-top button[role="switch"]');
    const viewOff = view();

    return new Promise((resolve) => setTimeout(() => resolve({
      before,
      calls,
      after: pillAfter
        ? { checked: pillAfter.getAttribute('aria-checked'), text: pillAfter.textContent }
        : null,
      viewOn,
      viewOff,
      topRevealsBeforeAnimationEnd,
      topRevealsAfterAnimationEnd,
      bayRevealsBeforeTimeout,
      revealsAfterTimeout: reveals('studio-top') + reveals('studio-bays'),
    }), 950));
  },
};

(async () => {
  const out = {};
  for (const [name, scenario] of Object.entries(SCENARIOS)) {
    if (!(name in inputs)) continue;
    const window = freshWindow();
    try {
      out[name] = await scenario(window, inputs[name]);
    } finally {
      window.close();
    }
  }
  process.stdout.write(JSON.stringify(out));
})().catch((e) => { process.stderr.write((e && e.stack) || String(e)); process.exit(1); });
"""


def _run_studio(workdir: Path, inputs: dict[str, object]) -> dict:
    """Run the named Studio scenarios in one node process and return their results."""
    _require_dom_runtime()
    harness = workdir / "studio_harness.cjs"
    harness.write_text(_STUDIO_HARNESS, encoding="utf-8")
    env = dict(os.environ)
    env["NODE_PATH"] = str(WEB_GOLDEN_NODE_MODULES)
    result = subprocess.run(
        [
            "node",
            "--import",
            "tsx",
            "--import",
            str(WORKER_URL_HOOKS),
            str(harness),
            json.dumps(inputs),
        ],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
        check=False,
    )
    assert result.returncode == 0, (
        f"Studio DOM harness failed:\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    assert result.stderr == "", f"Studio DOM harness wrote to stderr:\n{result.stderr}"
    out = json.loads(result.stdout)
    assert set(out) == set(inputs)
    return out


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
    return _run_studio(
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
    """Each ⓘ explanation ends with a Read more link to the metric's guide page.

    The links arrive after a take is on screen (application.getDocsLinks), and
    Studio re-renders the take with them. A metric the guide has no page for
    keeps its explanation without a link; the merged jitter / shimmer cell
    uses jitter's page.
    """
    cells = {cell["explain"]: cell for cell in studio_runs["readMore"]}

    pitch = cells["Explain Median pitch"]
    assert pitch["shown"]
    assert pitch["text"].startswith("Median pitch explained.")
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
    out = _run_studio(tmp_path, {"browserReports": reports})["browserReports"]

    assert "speaker_similarity" in out["browser"]
    assert "speaker_similarity" not in out["native_reason"]
    # The shipped PVQD model predates the current voice-quality methods, so the
    # browser build lists it under Not measured.
    assert "voice_quality_perception" in out["browser"]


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
