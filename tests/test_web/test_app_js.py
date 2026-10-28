"""Targeted regression tests for frontend result-loading behavior."""

from __future__ import annotations

import json
import subprocess
import textwrap
from pathlib import Path

import pytest

from tests.test_web.ts_source import extract_function_source, javascript_source

APP_JS_PATH = Path("web/app/studio/app.ts")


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
    assert result["notices"] == [["missingParts", ["Summary unavailable: summary boom"]]]
    assert result["studioBaysText"] == "Summary unavailable: summary boom"


@pytest.mark.requires_node
def test_load_results_combines_render_warnings_with_transcript_status_message() -> None:
    result = _run_load_results_scenario(
        {
            "buildSummaryThrows": True,
            "transcriptStatusMessage": "Transcription unavailable for this recording.",
            "transcript": None,
        }
    )

    assert result["notices"] == [
        [
            "missingParts",
            [
                "Summary unavailable: summary boom",
                "Transcription unavailable for this recording.",
            ],
        ]
    ]
    assert result["transcriptClearCalls"] == 1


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
    # loadResults must NOT refresh the library itself: its only caller (the
    # job watcher's onDone) already refreshed, and a second pass
    # double-fetched /sessions for every completed job.
    assert result["libraryRefreshCalls"] == 0
    assert result["notices"] == [
        ["missingParts", []],
        ["problem", "Couldn't load the audio", "Audio loading timed out."],
    ]


def _run_load_results_scenario(config: dict[str, object]) -> dict[str, object]:
    source = javascript_source(APP_JS_PATH)
    helper_source = extract_function_source(source, "function setSummaryFallbackState(message)")
    render_source = extract_function_source(source, "async function renderResultPayload(result)")
    load_results_source = extract_function_source(source, "async function loadResults(jobId)")
    config_json = json.dumps(config)

    script = textwrap.dedent(
        f"""
        const config = {config_json};
        {helper_source}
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
          'studio-player': createElement('studio-player'),
          'timeline-container': createElement('timeline-container'),
          'main-content': createElement('main-content'),
          'studio-bays': createElement('studio-bays'),
        }};
        elements['studio-player'].classList.add('hidden');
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
        const phraseCards = {{render() {{}}, clear() {{}}}};
        const sketchPanel = {{show() {{}}}};
        const genderPrefs = {{async ready() {{}}}};
        function element(id) {{return document.getElementById(id);}}
        function errorMessage(error) {{return error.message;}}
        const playerHost = elements['studio-player'];
        const timelineContainer = elements['timeline-container'];
        const mainContent = elements['main-content'];
        function showLibraryPage() {{}}
        const transport = {{
          setAudio() {{}}, setPlaying() {{}}, setReanalyze() {{}}, setRecording() {{}},
        }};
        let focusBackAfterRender = false;
        const shell = {{ focusBack() {{}} }};
        const noticeCalls = [];
        const notices = {{
          missingParts(lines) {{ noticeCalls.push(['missingParts', lines]); }},
          problem(title, caption) {{ noticeCalls.push(['problem', title, caption]); }},
        }};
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

        const studioLibrary = {{
          refreshCalls: 0, refresh() {{ this.refreshCalls += 1; }},
        }};
        let loadedResultId = null;
        let currentAudioArtifact = null;
        function syncTime() {{}}
        function renderTimelineHead() {{}}
        let currentSessionId = null;
        function showRecording() {{}}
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
            notices: noticeCalls,
            libraryRefreshCalls: studioLibrary.refreshCalls,
            studioBaysText: elements['studio-bays'].textContent,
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


def _run_load_audio_scenario(
    session: bool, has_audio: bool | None = None, *, repeat: bool = False
) -> dict[str, object]:
    """Run the real loadJob/loadSession with a spy audio loader.

    Returns the URL it loads plus the player's setAudio and setReanalyze calls. Guards the
    history-load '00:00 / 00:00' bug (a session must load audio from the
    session endpoint, not the expired job endpoint) and the F2 fix (a
    has_audio:false payload skips the request and disables the transport).
    """
    source = javascript_source(APP_JS_PATH)
    load_job = extract_function_source(source, "async function loadJob(jobId, options)")
    load_session = extract_function_source(source, "async function loadSession(sessionId)")
    call = "await loadSession('sess-1');" if session else "await loadJob('job-1', {});"
    has_audio_js = json.dumps(has_audio)
    script = textwrap.dedent(
        f"""
        let audioUrl = null;
        let releaseCount = 0;
        const audio = {{ pause() {{}}, load(u) {{ audioUrl = u; return Promise.resolve(); }} }};
        let currentJobId = null, currentSessionId = null, eventGeneration = 0;
        let loadedResultId = null;
        let currentAudioArtifact = null;
        const transportCalls = [];
        const reanalyzeCalls = [];
        const transport = {{
          setAudio(available) {{ transportCalls.push(available); }},
          setReanalyze(enabled) {{ reanalyzeCalls.push(enabled); }},
        }};
        const notices = {{ problem() {{}}, done() {{}} }};
        const mainContent = {{ classList: {{ contains: () => false }} }};
        function standInForReport() {{}}
        async function renderResultPayload() {{}}
        function showRecording() {{}}
        const sketchPanel = {{show() {{}}}};
        async function fetch() {{
          const payload = {{ result: {{}}, filename: 'x' }};
          if ({has_audio_js} !== null) payload.has_audio = {has_audio_js};
          return {{ ok: true, async json() {{ return payload; }} }};
        }}
        const window = {{}};
        let studioLoadGeneration = 0;
        const studioLibrary = {{setActive() {{}}, labelOf: () => ''}};
        function errorMessage(error) {{return error.message;}}
        // The runtime is installed: opening a report asks nothing.
        async function reportRuntimeAgreed() {{ return true; }}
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
            reanalyzeCalls,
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
    assert result["transportCalls"] == [True]
    assert result["reanalyzeCalls"] == [True]  # a re-run is possible


@pytest.mark.requires_node
def test_job_audio_loads_from_job_endpoint() -> None:
    result = _run_load_audio_scenario(session=False)
    assert result["audioUrl"] == "/api/v1/jobs/job-1/audio"


@pytest.mark.requires_node
def test_session_without_audio_skips_request_and_disables_transport() -> None:
    # has_audio:false means playback is impossible — the client must not fire
    # a doomed audio request, and the player must disable.
    result = _run_load_audio_scenario(session=True, has_audio=False)
    assert result["audioUrl"] is None
    assert result["transportCalls"] == [False]
    # Re-analyze needs the stored audio: without it the button ends disabled
    # instead of offering a re-run that can only fail.
    assert result["reanalyzeCalls"] == [True, False]


@pytest.mark.requires_node
def test_replacing_recording_releases_previous_audio_artifact() -> None:
    assert _run_load_audio_scenario(session=True, repeat=True)["releaseCount"] == 1
