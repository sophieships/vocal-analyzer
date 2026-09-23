"""Targeted regression tests for frontend result-loading behavior."""

from __future__ import annotations

import json
import subprocess
import textwrap
from pathlib import Path

import pytest

from tests.test_web.ts_source import javascript_source

APP_JS_PATH = Path("web/app/studio/app.ts")
DOM_HELPERS_PATH = Path("web/app/dom-helpers.ts")


def _extract_function_source(source: str, signature: str) -> str:
    start = source.index(signature.split("(")[0] + "(")
    brace_start = source.index("{", start)
    depth = 0

    for idx in range(brace_start, len(source)):
        char = source[idx]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return source[start : idx + 1]

    raise ValueError(f"Could not extract function body for: {signature}")


@pytest.mark.requires_node
def test_compare_reads_method_versions_from_saved_analysis() -> None:
    source = javascript_source(APP_JS_PATH)
    helpers = "\n".join([
        _extract_function_source(source, "function metricValue(result, key)"),
        _extract_function_source(source, "function sessionModel(id, payload)"),
    ])
    logic = "const compareLogic = require('./web/app/studio/compare-logic.ts');"
    script = f"""
      globalThis.window = globalThis;
      const recFormat = {{dateLabel: () => 'today'}};
      const {{sessionHeadlines}} = require('./web/app/application/headlines.ts');
      window.apiClient = {{getSessionAudio: id => '/audio/' + id}};
      {helpers}
      {logic}
      const old = sessionModel('old', {{result: {{analysis: {{}}}}}});
      const current = sessionModel('new', {{result: {{analysis: {{
        analysis_method_version: {{corrected_h1_h2_db: '2'}}
      }}}}}});
      console.log(JSON.stringify({{
        legacy: old.analysis_method_version,
        current: current.analysis_method_version,
        changed: compareLogic.methodMismatches(old, current)
      }}));
    """
    completed = subprocess.run(
        ["node", "--import", "tsx", "-e", script], check=True, capture_output=True, text=True
    )
    assert json.loads(completed.stdout) == {
        "legacy": "1",
        "current": {"corrected_h1_h2_db": "2"},
        "changed": ["corrected_h1_h2_db"],
    }


@pytest.mark.requires_node
def test_load_results_preserves_partial_results_when_summary_render_fails() -> None:
    result = _run_load_results_scenario(
        {
            "buildSummaryThrows": True,
            "transcriptStatusMessage": None,
            "transcript": {
                "segments": [{"text": "hello", "start": 0.0, "end": 0.5}],
                "vowel_formants": [],
            },
        }
    )

    assert result["mainContentHidden"] is False
    assert result["timelineHidden"] is False
    assert result["transcriptSetDataCalls"] == 1
    assert result["statusMessages"] == [
        "Results loaded with warnings. Summary unavailable: summary boom"
    ]
    assert result["studioBaysText"] == "Summary unavailable: summary boom"


@pytest.mark.requires_node
def test_export_session_json_handles_non_json_error_response() -> None:
    result = _run_download_helper_scenario(
        "export",
        {
            "ok": False,
            "body": "<html>server error</html>",
            "contentType": "text/html",
        },
    )

    assert result["operations"] == ["exportSession"]
    assert result["downloadCount"] == 0
    assert result["statusMessages"] == ["Failed to export session JSON: Export request failed."]


@pytest.mark.requires_node
def test_download_session_audio_reports_failed_response_without_anchor() -> None:
    result = _run_download_helper_scenario(
        "audio",
        {
            "ok": False,
            "body": json.dumps({"message": "Audio artifact missing."}),
            "contentType": "application/json",
        },
    )

    assert result["operations"] == ["sessionAudio"]
    assert result["downloadCount"] == 0
    assert result["statusMessages"] == [
        "Downloading session audio...",
        "Failed to download session audio: Audio artifact missing.",
    ]


@pytest.mark.requires_node
def test_download_session_audio_streams_after_successful_head_probe() -> None:
    result = _run_download_helper_scenario(
        "audio",
        {
            "ok": True,
            "body": "",
            "contentType": "audio/wav",
        },
    )

    assert result["operations"] == ["sessionAudio"]
    assert result["downloads"] == [
        {
            "href": "/api/v1/sessions/session-1/audio",
            "download": "Voice-Take.wav",
            "clickCount": 1,
        }
    ]
    assert result["statusMessages"] == ["Downloading session audio..."]


@pytest.mark.requires_node
def test_load_results_combines_render_warnings_with_transcript_status_message() -> None:
    result = _run_load_results_scenario(
        {
            "buildSummaryThrows": True,
            "transcriptStatusMessage": "Transcription unavailable for this recording.",
            "transcript": None,
        }
    )

    assert result["statusMessages"] == [
        "Results loaded with warnings. "
        "Summary unavailable: summary boom Transcription unavailable for this recording."
    ]
    assert result["transcriptClearCalls"] == 1


@pytest.mark.requires_node
def test_load_results_adds_resolved_whisper_backend_to_transport_meta() -> None:
    result = _run_load_results_scenario(
        {
            "buildSummaryThrows": False,
            "transcriptStatus": {
                "state": "available",
                "model": "small",
                "requested_backend": "auto",
                "backend": "mlx",
            },
            "transcript": {
                "model_name": "small",
                "segments": [{"text": "hello", "start": 0.0, "end": 0.5}],
                "vowel_formants": [],
            },
        }
    )

    assert result["transportMetaText"] == "Whisper small · auto -> mlx"


@pytest.mark.requires_node
def test_load_results_renders_dashboard_when_audio_load_times_out() -> None:
    result = _run_load_results_scenario(
        {
            "audioLoadRejects": True,
            "audioLoadMessage": "Audio loading timed out.",
            "buildSummaryThrows": False,
            "transcriptStatusMessage": None,
            "transcript": None,
        }
    )

    assert result["mainContentHidden"] is False
    assert result["timelineHidden"] is False
    # loadResults must NOT refresh the history sidebar / library itself: its
    # only caller (the job watcher's onDone) already refreshed, and a second
    # pass double-fetched /sessions for every completed job.
    assert result["historyRefreshCalls"] == 0
    assert result["statusMessages"] == ["Failed to load audio: Audio loading timed out."]


def _run_load_results_scenario(config: dict[str, object]) -> dict[str, object]:
    source = javascript_source(APP_JS_PATH)
    helper_source = _extract_function_source(source, "function setSummaryFallbackState(message)")
    transcription_meta_source = _extract_function_source(
        source,
        "function formatTranscriptionMeta(result)",
    )
    render_source = _extract_function_source(source, "async function renderResultPayload(result)")
    load_results_source = _extract_function_source(source, "async function loadResults(jobId)")
    config_json = json.dumps(config)

    script = textwrap.dedent(
        f"""
        const config = {config_json};
        {helper_source}
        {transcription_meta_source}
        {render_source}
        {load_results_source}

        class ClassList {{
          constructor(initial = []) {{
            this._set = new Set(initial);
          }}

          add(name) {{ this._set.add(name); }}
          remove(name) {{ this._set.delete(name); }}
          contains(name) {{ return this._set.has(name); }}
        }}

        function createElement(id = '') {{
          return {{
            id,
            classList: new ClassList(),
            style: {{}},
            children: [],
            textContent: '',
            appendChild(child) {{
              this.children.push(child);
              this.textContent += child.textContent || '';
            }},
            replaceChildren(...children) {{
              this.children = [...children];
              this.textContent = children.map((child) => child.textContent || '').join('');
            }},
          }};
        }}

        const elements = {{
          'player-bar': createElement('player-bar'),
          'timeline-container': createElement('timeline-container'),
          'main-content': createElement('main-content'),
          'empty-state': createElement('empty-state'),
          'studio-bays': createElement('studio-bays'),
        }};
        elements['player-bar'].classList.add('hidden');
        elements['timeline-container'].classList.add('hidden');
        elements['main-content'].classList.add('hidden');

        const document = {{
          getElementById(id) {{
            return elements[id];
          }},
          createElement(tag) {{
            return {{
              tag,
              style: {{}},
              textContent: '',
              children: [],
              appendChild(child) {{
                this.children.push(child);
                this.textContent += child.textContent || '';
              }},
            }};
          }},
        }};

        const window = {{
          apiClient: {{
            getJob(jobId) {{ return '/api/v1/jobs/' + jobId; }},
            getJobAudio(jobId) {{ return '/api/v1/jobs/' + jobId + '/audio'; }},
            getJobEvents(jobId) {{ return '/api/v1/jobs/' + jobId + '/events'; }},
          }},
          VocalAnalyzerStudio: {{
            render() {{ if (config.buildSummaryThrows) throw new Error('summary boom'); }},
            clear() {{}},
          }},
        }};
        const studio = window.VocalAnalyzerStudio;
        const phraseChips = {{render() {{}}, clear() {{}}}};
        const genderPrefs = {{async ready() {{}}}};
        function element(id) {{return document.getElementById(id);}}
        function errorMessage(error) {{return error.message;}}
        const playerBar = elements['player-bar'];
        const timelineContainer = elements['timeline-container'];
        const mainContent = elements['main-content'];
        const emptyState = elements['empty-state'];
        const transportMeta = createElement('transport-meta');
        const playBtn = {{ innerHTML: '' }};
        const statusMessages = [];
        const timeline = {{
          setData() {{}},
        }};
        const transcript = {{
          setDataCalls: 0,
          clearCalls: 0,
          setData() {{ this.setDataCalls += 1; }},
          clear() {{ this.clearCalls += 1; }},
        }};
        const audio = {{
          pause() {{}},
          load() {{
            if (config.audioLoadRejects) {{
              return Promise.reject(new Error(config.audioLoadMessage));
            }}
            return Promise.resolve();
          }},
        }};

        const history = {{ refreshCalls: 0, refresh() {{ this.refreshCalls += 1; }} }};
        let loadedResultId = null;
        let currentAudioArtifact = null;
        const reanalyzeBtn = {{ disabled: true, style: {{}} }};
        const TRANSPORT_NO_AUDIO_NOTE = 'playback unavailable for this recording';
        function setTransportAudio() {{}}
        function setPlayIcon() {{}}
        function updateTimeDisplay() {{}}
        function applyPreferredZoom() {{}}
        function setStatus(message) {{
          statusMessages.push(message);
        }}
        function requestAnimationFrame(callback) {{
          callback();
          return 1;
        }}
        async function fetch() {{
          return {{
            ok: true,
            async json() {{
            return {{
              result: {{
                timeline: {{}},
                ranges: {{}},
                transcript: config.transcript,
                transcript_status: config.transcriptStatus
                  ? config.transcriptStatus
                  : config.transcriptStatusMessage
                  ? {{ message: config.transcriptStatusMessage }}
                  : null,
              }},
            }};
          }},
        }};
        }}

        globalThis.document = document;
        globalThis.requestAnimationFrame = requestAnimationFrame;
        globalThis.fetch = fetch;
        const application = {{
          getJob: async () => (await fetch()).json(),
          jobAudio: async id => ({{url: '/api/v1/jobs/' + id + '/audio', release() {{}}}}),
        }};

        (async () => {{
          await loadResults('job-1');
          console.log(JSON.stringify({{
            mainContentHidden: mainContent.classList.contains('hidden'),
            timelineHidden: timelineContainer.classList.contains('hidden'),
            transcriptSetDataCalls: transcript.setDataCalls,
            transcriptClearCalls: transcript.clearCalls,
            statusMessages,
            historyRefreshCalls: history.refreshCalls,
            studioBaysText: elements['studio-bays'].textContent,
            transportMetaText: transportMeta.textContent,
          }}));
        }})().catch((error) => {{
          console.error(error);
          process.exit(1);
        }});
        """
    )

    completed = subprocess.run(
        ["node", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        cwd=Path.cwd(),
    )
    return json.loads(completed.stdout.strip())


def _run_apply_preferred_zoom(prefs_payload: str) -> list[str]:
    """Run the real applyPreferredZoom with a spy timeline and a fake prefs store.

    `prefs_payload` is the JS expression `prefs.get()` returns.
    Returns the modes passed to timeline.setZoomMode.
    """
    fn = _extract_function_source(javascript_source(APP_JS_PATH), "function applyPreferredZoom()")
    script = textwrap.dedent(
        f"""
        const calls = [];
        const timeline = {{ setZoomMode(mode) {{ calls.push(mode); return mode; }} }};
        function syncZoomButtons() {{}}
        const prefs = {{ get() {{ return {prefs_payload}; }} }};
        {fn}
        applyPreferredZoom();
        console.log(JSON.stringify(calls));
        """
    )
    completed = subprocess.run(
        ["node", "--import", "tsx", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        cwd=Path.cwd(),
    )
    return json.loads(completed.stdout.strip())


@pytest.mark.requires_node
def test_apply_preferred_zoom_honors_full_preference() -> None:
    # The whole point of the wiring (decision #11): a saved 'full' default opens
    # the timeline at full, not phrase.
    assert _run_apply_preferred_zoom('{"display": {"default_timeline_zoom": "full"}}') == ["full"]


@pytest.mark.requires_node
def test_apply_preferred_zoom_defaults_to_phrase() -> None:
    # No prefs loaded, and prefs present but missing the display field, both fall
    # back to phrase rather than passing undefined to setZoomMode.
    assert _run_apply_preferred_zoom("null") == ["phrase"]
    assert _run_apply_preferred_zoom('{"display": {}}') == ["phrase"]


def _run_load_audio_scenario(
    session: bool, has_audio: bool | None = None, *, repeat: bool = False
) -> dict[str, object]:
    """Run the real loadJob/loadSession with a spy audio loader.

    Returns the URL it loads plus the setTransportAudio calls. Guards the
    history-load '00:00 / 00:00' bug (a session must load audio from the
    session endpoint, not the expired job endpoint) and the F2 fix (a
    has_audio:false payload skips the request and disables the transport).
    """
    source = javascript_source(APP_JS_PATH)
    load_job = _extract_function_source(source, "async function loadJob(jobId, options)")
    load_session = _extract_function_source(source, "async function loadSession(sessionId)")
    call = "await loadSession('sess-1');" if session else "await loadJob('job-1', {});"
    has_audio_js = json.dumps(has_audio)
    script = textwrap.dedent(
        f"""
        let audioUrl = null;
        let releaseCount = 0;
        const audio = {{ pause() {{}}, load(u) {{ audioUrl = u; return Promise.resolve(); }} }};
        const playBtn = {{}};
        const reanalyzeBtn = {{ disabled: true, style: {{}} }};
        let currentJobId = null, currentSessionId = null, eventGeneration = 0;
        let loadedResultId = null;
        let currentAudioArtifact = null;
        const TRANSPORT_NO_AUDIO_NOTE = 'playback unavailable for this recording';
        const transportCalls = [];
        function setTransportAudio(available, note) {{
          transportCalls.push({{ available, note: note || null }});
        }}
        function setPlayIcon() {{}}
        function setStatus() {{}}
        function updateTimeDisplay() {{}}
        function readApiError(_d, f) {{ return f; }}
        async function renderResultPayload() {{}}
        async function fetch() {{
          const payload = {{ result: {{}}, filename: 'x' }};
          if ({has_audio_js} !== null) payload.has_audio = {has_audio_js};
          return {{ ok: true, async json() {{ return payload; }} }};
        }}
        const window = {{}};
        let studioLoadGeneration = 0;
        let lastLoadedStatus = '';
        const studioLibrary = {{setActive() {{}}}};
        function errorMessage(error) {{return error.message;}}
        const application = {{
          getJob: async () => (await fetch()).json(),
          getSession: async () => (await fetch()).json(),
          jobAudio: async id => ({{url: '/api/v1/jobs/' + id + '/audio',
            release() {{ releaseCount += 1; }}}}),
          sessionAudio: async id => ({{url: '/api/v1/sessions/' + id + '/audio',
            release() {{ releaseCount += 1; }}}}),
        }};
        {load_job}
        {load_session}
        (async () => {{
          {call}
          {call if repeat else ""}
          console.log(JSON.stringify({{
            audioUrl,
            releaseCount,
            transportCalls,
            reanalyzeDisabled: reanalyzeBtn.disabled,
            reanalyzeDisplay: reanalyzeBtn.style.display === undefined
              ? null : reanalyzeBtn.style.display,
          }}));
        }})()
          .catch((e) => {{ console.error(e); process.exit(1); }});
        """
    )
    completed = subprocess.run(
        ["node", "--import", "tsx", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        cwd=Path.cwd(),
    )
    return json.loads(completed.stdout.strip())


@pytest.mark.requires_node
def test_session_audio_loads_from_session_endpoint() -> None:
    # A persisted session's job has expired, so its audio must come from the
    # session endpoint — else the player stays at "00:00 / 00:00" (the bug).
    result = _run_load_audio_scenario(session=True)
    assert result["audioUrl"] == "/api/v1/sessions/sess-1/audio"
    assert result["transportCalls"] == [{"available": True, "note": None}]
    assert result["reanalyzeDisabled"] is False
    assert result["reanalyzeDisplay"] == ""  # visible when a re-run is possible


@pytest.mark.requires_node
def test_job_audio_loads_from_job_endpoint() -> None:
    result = _run_load_audio_scenario(session=False)
    assert result["audioUrl"] == "/api/v1/jobs/job-1/audio"


@pytest.mark.requires_node
def test_session_without_audio_skips_request_and_disables_transport() -> None:
    # has_audio:false means playback is impossible — the client must not fire
    # a doomed audio request, and the transport must disable with the note.
    result = _run_load_audio_scenario(session=True, has_audio=False)
    assert result["audioUrl"] is None
    assert result["transportCalls"] == [
        {"available": False, "note": "playback unavailable for this recording"}
    ]
    # Re-analyze needs the stored audio: without it the button hides instead
    # of offering a re-run that can only fail.
    assert result["reanalyzeDisabled"] is True
    assert result["reanalyzeDisplay"] == "none"


def _run_download_helper_scenario(
    action: str,
    response_config: dict[str, object],
) -> dict[str, object]:
    source = javascript_source(APP_JS_PATH)
    helper_sources = "\n".join(
        [
            _extract_function_source(source, "function readApiError(data, fallback)"),
            _extract_function_source(source, "function safeDownloadName(value, fallback)"),
            _extract_function_source(
                javascript_source(DOM_HELPERS_PATH), "function triggerDownload(url, filename)"
            ),
            _extract_function_source(
                source,
                "async function exportSessionJson(sessionId, filename)",
            ),
            _extract_function_source(
                source,
                "async function downloadSessionAudio(sessionId, filename)",
            ),
        ]
    )
    response_json = json.dumps(response_config)

    script = textwrap.dedent(
        f"""
        const responseConfig = {response_json};
        {helper_sources}

        const statusMessages = [];
        const downloads = [];
        const operations = [];
        const document = {{
          body: {{
            appendChild(link) {{
              downloads.push(link);
            }},
          }},
          createElement(tag) {{
            return {{
              tag,
              href: '',
              download: '',
              clickCount: 0,
              click() {{ this.clickCount += 1; }},
              remove() {{}},
            }};
          }},
        }};

        const window = {{}};
        let studioLoadGeneration = 0;
        let lastLoadedStatus = '';
        const studioLibrary = {{setActive() {{}}}};
        function errorMessage(error) {{return error.message;}}
        const application = {{
          async exportSession() {{
            operations.push('exportSession');
            throw new Error('Export request failed.');
          }},
          async sessionAudio() {{
            operations.push('sessionAudio');
            if (!responseConfig.ok) throw new Error(JSON.parse(responseConfig.body).message);
            return {{ url: '/api/v1/sessions/session-1/audio', release() {{}} }};
          }},
        }};

        const URL = {{
          createObjectURL() {{ return 'blob:download'; }},
          revokeObjectURL() {{}},
        }};

        class Blob {{
          constructor(parts, options) {{
            this.parts = parts;
            this.options = options;
          }}
        }}

        function setStatus(message) {{
          statusMessages.push(message);
        }}

        function setTimeout(callback) {{
          callback();
        }}

        globalThis.document = document;
        globalThis.window = window;
        globalThis.URL = URL;
        globalThis.Blob = Blob;
        globalThis.setTimeout = setTimeout;

        (async () => {{
          if ({json.dumps(action)} === 'export') {{
            await exportSessionJson('session-1', 'Voice Take');
          }} else {{
            await downloadSessionAudio('session-1', 'Voice Take.wav');
          }}
          console.log(JSON.stringify({{
            operations,
            downloadCount: downloads.length,
            downloads: downloads.map((link) => ({{
              href: link.href,
              download: link.download,
              clickCount: link.clickCount,
            }})),
            statusMessages,
          }}));
        }})().catch((error) => {{
          console.error(error);
          process.exit(1);
        }});
        """
    )

    completed = subprocess.run(
        ["node", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        cwd=Path.cwd(),
    )
    return json.loads(completed.stdout.strip())


@pytest.mark.requires_node
def test_transport_disables_honestly_when_audio_is_unavailable() -> None:
    """setTransportAudio must disable play/speed/scrub and label the bar.

    Guards the F2/N4 review fix: a recording without playable audio renders
    a visibly disabled transport with a "playback unavailable" note rather
    than a full-featured player that silently does nothing.
    """
    source = javascript_source(APP_JS_PATH)
    set_play_icon = _extract_function_source(source, "function setPlayIcon(playing)")
    set_transport = _extract_function_source(source, "function setTransportAudio(available, note)")
    update_scrub = _extract_function_source(source, "function updateScrub()")
    update_time = _extract_function_source(source, "function updateTimeDisplay()")
    format_time = _extract_function_source(source, "function formatTime(s)")

    script = textwrap.dedent(
        f"""
        function stubEl() {{
          return {{
            disabled: false,
            textContent: '',
            attrs: {{}},
            classes: new Set(),
            classList: {{
              toggle(name, force) {{
                if (force) this._owner.classes.add(name);
                else this._owner.classes.delete(name);
              }},
            }},
            setAttribute(k, v) {{ this.attrs[k] = v; }},
            style: {{}},
          }};
        }}
        const playBtn = stubEl(); playBtn.classList._owner = playBtn;
        const speedBtn = stubEl(); speedBtn.classList._owner = speedBtn;
        const scrubEl = stubEl(); scrubEl.classList._owner = scrubEl;
        const scrubFill = stubEl();
        const scrubHead = stubEl();
        const timeDisplay = stubEl();
        const transportMeta = stubEl();
        transportMeta.textContent = '5:12 · loaded from history';
        const audio = {{ currentTime: 0, duration: 329 }};
        let transportAudioAvailable = true;

        {format_time}
        {set_play_icon}
        {update_scrub}
        {update_time}
        {set_transport}

        setTransportAudio(false, 'playback unavailable for this recording');
        // Re-applying must not duplicate the note.
        setTransportAudio(false, 'playback unavailable for this recording');
        const disabledState = {{
          playDisabled: playBtn.disabled,
          speedDisabled: speedBtn.disabled,
          scrubAriaDisabled: scrubEl.attrs['aria-disabled'],
          scrubHasDisabledClass: scrubEl.classes.has('disabled'),
          time: timeDisplay.textContent,
          meta: transportMeta.textContent,
          playTitle: playBtn.title,
          playAria: playBtn.attrs['aria-label'],
          available: transportAudioAvailable,
        }};

        setTransportAudio(true);
        const enabledState = {{
          playDisabled: playBtn.disabled,
          speedDisabled: speedBtn.disabled,
          scrubAriaDisabled: scrubEl.attrs['aria-disabled'],
          scrubHasDisabledClass: scrubEl.classes.has('disabled'),
          time: timeDisplay.textContent,
          ariaMax: scrubEl.attrs['aria-valuemax'],
          available: transportAudioAvailable,
        }};

        console.log(JSON.stringify({{ disabledState, enabledState }}));
        """
    )

    completed = subprocess.run(
        ["node", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        cwd=Path.cwd(),
    )
    result = json.loads(completed.stdout.strip())

    disabled = result["disabledState"]
    assert disabled["playDisabled"] is True
    assert disabled["speedDisabled"] is True
    assert disabled["scrubAriaDisabled"] == "true"
    assert disabled["scrubHasDisabledClass"] is True
    # Quiet no-audio state: the time slot says so; the note moves to the
    # disabled play control (title + aria) instead of polluting the meta line.
    assert disabled["time"] == "no audio"
    assert disabled["available"] is False
    assert disabled["meta"] == "5:12 · loaded from history"
    assert disabled["playTitle"] == "playback unavailable for this recording"
    assert disabled["playAria"] == "playback unavailable for this recording"

    enabled = result["enabledState"]
    assert enabled["playDisabled"] is False
    assert enabled["speedDisabled"] is False
    assert enabled["scrubAriaDisabled"] == "false"
    assert enabled["scrubHasDisabledClass"] is False
    assert enabled["time"] == "00:00 / 05:29"
    assert enabled["ariaMax"] == "329"
    assert enabled["available"] is True


@pytest.mark.requires_node
def test_transport_meta_built_from_stored_result() -> None:
    """The meta line reads "duration · sample rate · analyzed date" from the
    stored analysis result, so a history session whose audio sidecar is gone
    still gets a complete line (it used to carry only the duration plus a
    "loaded from history" tag); with nothing available it falls back."""
    source = javascript_source(APP_JS_PATH)
    # clockTime/analyzedDateLabel delegate to the shared vaRecFormat module —
    # load it for real so the harness exercises the same formatter the app does.
    rec_format = "const recFormat = require('./web/app/recordings-format.ts');"
    helpers = "\n".join(
        [
            _extract_function_source(source, "function clockTime(seconds)"),
            _extract_function_source(source, "function metricValue(result, key)"),
            _extract_function_source(source, "function formatSampleRate(sr)"),
            _extract_function_source(source, "function analyzedDateLabel(timestamp)"),
            _extract_function_source(source, "function buildTransportMeta(payload)"),
        ]
    )
    script = textwrap.dedent(
        f"""
        {rec_format}
        globalThis.window = globalThis;
        {helpers}
        const full = buildTransportMeta({{
          timestamp: '2026-04-11T10:00:00+00:00',
          result: {{ metrics: [
            {{ key: 'duration_seconds', value: 329.4 }},
            {{ key: 'sample_rate', value: 44100 }},
          ] }},
        }});
        const integerKhz = buildTransportMeta({{
          result: {{ metrics: [{{ key: 'sample_rate', value: 48000 }}] }},
        }});
        const listDuration = buildTransportMeta({{ duration_seconds: 61 }});
        const empty = buildTransportMeta({{}});
        console.log(JSON.stringify({{ full, integerKhz, listDuration, empty }}));
        """
    )
    completed = subprocess.run(
        ["node", "--import", "tsx", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        cwd=Path.cwd(),
    )
    result = json.loads(completed.stdout.strip())
    assert result["full"].startswith("5:12 · 44.1 kHz · analyzed ")
    assert result["integerKhz"] == "48 kHz"
    assert result["listDuration"] == "1:01"
    assert result["empty"] == "analyzed locally"


@pytest.mark.requires_node
def test_submissions_read_fresh_shared_settings() -> None:
    source = javascript_source(APP_JS_PATH)
    functions = "\n".join(
        _extract_function_source(source, signature)
        for signature in (
            "async function collectSettingsObject()",
            "async function getRealtimeConfig()",
        )
    )
    script = (
        functions
        + r"""
const assert = require('node:assert/strict');
let settings = {pitch_floor: 80, pitch_ceiling: 500, formant_mode: 'per_vowel',
  adaptive_pitch: false, optimize_formant_ceiling: true, model: 'small', backend: 'auto',
  goal_profile: 'androgynous_reference', sibilant_method: 'off', alignment_backend: 'mfa',
  alignment_language: 'en', speaker_similarity_method: 'cosine', speaker_reference: 'voice'};
const application = {getConfig: async () => ({analysis_settings: {...settings}})};
global.fetch = async () => ({ok: true, json: async () => ({analysis_settings: {...settings}})});
(async () => {
  const upload = await collectSettingsObject();
  const rerun = await collectSettingsObject();
  assert.deepEqual(upload, rerun);
  const live = await getRealtimeConfig();
  for (const [key, value] of Object.entries(settings)) {
    assert.equal(live[key], value);
    assert.equal(upload[key], value);
  }
  settings.model = 'medium';
  const next = await collectSettingsObject();
  assert.equal(next.model, 'medium');
})().catch(error => { console.error(error); process.exit(1); });
"""
    )
    subprocess.run(
        ["node", "--import", "tsx", "-e", script], check=True, capture_output=True, text=True
    )


@pytest.mark.requires_node
def test_replacing_recording_releases_previous_audio_artifact() -> None:
    assert _run_load_audio_scenario(session=True, repeat=True)["releaseCount"] == 1
