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
    # The timeline and the transcript are shown although the summary failed.
    assert len(result["playbackShowArgs"]) == 1
    assert result["notices"] == [["missingParts", ["Summary unavailable: summary boom"]]]
    assert result["studioBaysText"] == "Summary unavailable: summary boom"


@pytest.mark.requires_node
def test_load_results_combines_render_warnings_with_transcript_status_message() -> None:
    result = _run_load_results_scenario(
        {
            "buildSummaryThrows": True,
            "transcriptStatusMessage": "Transcription unavailable for this recording.",
            "transcript": None,
            "playbackWarnings": ["Timeline unavailable: No timeline data."],
        }
    )

    assert result["notices"] == [
        [
            "missingParts",
            [
                "Summary unavailable: summary boom",
                "Timeline unavailable: No timeline data.",
                "Transcription unavailable for this recording.",
            ],
        ]
    ]
    # The playback parts take the whole report, which here has no transcript.
    assert [args["transcript"] for args in result["playbackShowArgs"]] == [None]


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
    assert len(result["playbackShowArgs"]) == 1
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
          'main-content': createElement('main-content'),
          'studio-bays': createElement('studio-bays'),
        }};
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
            setReanalyze() {{}},
          }},
        }};
        const studio = window.VocalAnalyzerStudio;
        function element(id) {{return document.getElementById(id);}}
        function errorMessage(error) {{return error.message;}}
        const mainContent = elements['main-content'];
        function showLibraryPage() {{}}
        const transport = {{
          setAudio() {{}}, setPlaying() {{}},
        }};
        let focusBackAfterRender = false;
        const shell = {{ focusBack() {{}} }};
        const noticeCalls = [];
        const notices = {{
          missingParts(lines) {{ noticeCalls.push(['missingParts', lines]); }},
          problem(title, caption) {{ noticeCalls.push(['problem', title, caption]); }},
        }};
        // The reading's playback (playback.ts): it shows the report's timeline and transcript and
        // returns the warnings for the parts it could not show; audio that will not load leaves
        // none attached.
        const playbackShowArgs = [];
        const playback = {{
          show(result) {{ playbackShowArgs.push(result); return config.playbackWarnings ?? []; }},
          async attach() {{
            if (config.audioLoadRejects) {{
              transport.setAudio(false);
              throw new Error(config.audioLoadMessage);
            }}
            transport.setAudio(true);
          }},
          detach() {{ transport.setAudio(false); }},
        }};

        // Editing the words (transcript-edits.ts): the reading tells it which recording opened.
        const edits = {{open() {{}}}};
        const studioLibrary = {{
          refreshCalls: 0, refresh() {{ this.refreshCalls += 1; }},
        }};
        let loadedResultId = null;
        let currentSessionId = null;
        // No recording opened since the upload started, and no newer load (app.ts).
        let shownArg = null;
        let studioLoadGeneration = 0;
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
            playbackShowArgs,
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
    has_audio: bool | None = None, *, repeat: bool = False
) -> dict[str, object]:
    """Run the real loadSession with a spy audio loader.

    Returns the URL it loads plus the player's setAudio and the reading's setReanalyze calls.
    Guards the history-load '00:00 / 00:00' bug (a session must load audio from the
    session endpoint, not the expired job endpoint) and the F2 fix (a
    has_audio:false payload skips the request and disables the transport).
    """
    source = javascript_source(APP_JS_PATH)
    load_session = extract_function_source(source, "async function loadSession(sessionId)")
    call = "await loadSession('sess-1');"
    has_audio_js = json.dumps(has_audio)
    script = textwrap.dedent(
        f"""
        let audioUrl = null;
        let releaseCount = 0;
        let currentJobId = null, currentSessionId = null, eventGeneration = 0;
        let loadedResultId = null;
        const transportCalls = [];
        const reanalyzeCalls = [];
        // The reading's playback (playback.ts): what it loads, and the transport's audio state.
        let attached = null;
        const playback = {{
          async attach(artifact) {{
            attached?.release();
            attached = artifact;
            audioUrl = artifact.url;
            transportCalls.push(true);
          }},
          detach() {{
            attached?.release();
            attached = null;
            transportCalls.push(false);
          }},
        }};
        const studio = {{
          setReanalyze(enabled) {{ reanalyzeCalls.push(enabled); }},
        }};
        const notices = {{ problem() {{}}, done() {{}} }};
        const mainContent = {{ classList: {{ contains: () => false }} }};
        async function renderResultPayload() {{}}
        function showRecording() {{}}
        async function fetch() {{
          const payload = {{ result: {{}}, filename: 'x' }};
          if ({has_audio_js} !== null) payload.has_audio = {has_audio_js};
          return {{ ok: true, async json() {{ return payload; }} }};
        }}
        const window = {{}};
        let studioLoadGeneration = 0;
        const studioLibrary = {{setActive() {{}}, labelOf: () => ''}};
        const edits = {{open() {{}}}};
        // The goal and bands the reading was presented against (presented-for.ts).
        const bands = {{presentedNow: async () => null, noteOpened() {{}}}};
        function errorMessage(error) {{return error.message;}}
        // The runtime is installed: opening a report asks nothing.
        const reportStandIn = {{show() {{}}, runtimeAgreed: async () => true}};
        // No Practice take is analyzing (pending-reading.ts).
        const pending = {{open: () => false}};
        const application = {{
          getSession: async () => (await fetch()).json(),
          sessionAudio: async id => ({{url: '/api/v1/sessions/' + id + '/audio',
            release() {{ releaseCount += 1; }}}}),
        }};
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
    result = _run_load_audio_scenario()
    assert result["audioUrl"] == "/api/v1/sessions/sess-1/audio"
    assert result["transportCalls"] == [True]
    assert result["reanalyzeCalls"] == [True]  # a re-run is possible


@pytest.mark.requires_node
def test_session_without_audio_skips_request_and_disables_transport() -> None:
    # has_audio:false means playback is impossible — the client must not fire
    # a doomed audio request, and the player must disable.
    result = _run_load_audio_scenario(has_audio=False)
    assert result["audioUrl"] is None
    assert result["transportCalls"] == [False]
    # Re-analyze needs the stored audio: without it the button ends disabled
    # instead of offering a re-run that can only fail.
    assert result["reanalyzeCalls"] == [True, False]


@pytest.mark.requires_node
def test_replacing_recording_releases_previous_audio_artifact() -> None:
    assert _run_load_audio_scenario(repeat=True)["releaseCount"] == 1
