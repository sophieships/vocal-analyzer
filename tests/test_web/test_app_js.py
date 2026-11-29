"""Targeted regression tests for drawing a report in the reading (renderResultPayload)."""

from __future__ import annotations

import json
import subprocess
import textwrap
from pathlib import Path

import pytest

from tests.test_web.ts_source import extract_function_source, javascript_source

APP_JS_PATH = Path("web/app/studio/app.ts")
DOM_HELPERS_PATH = Path("web/app/shared/dom-helpers.ts")


@pytest.mark.requires_node
def test_report_render_preserves_partial_results_when_summary_render_fails() -> None:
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
    assert result["studioTopText"] == "Summary unavailable: summary boom"


@pytest.mark.requires_node
def test_report_render_combines_render_warnings_with_transcript_status_message() -> None:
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


def _run_load_results_scenario(config: dict[str, object]) -> dict[str, object]:
    source = javascript_source(APP_JS_PATH)
    helper_source = extract_function_source(source, "function setSummaryFallbackState(message)")
    render_source = extract_function_source(source, "async function renderResultPayload(result)")
    error_message_source = extract_function_source(
        javascript_source(DOM_HELPERS_PATH), "function errorMessage(error)"
    )
    config_json = json.dumps(config)

    script = textwrap.dedent(
        f"""
        const config = {config_json};
        {helper_source}
        {render_source}
        {error_message_source}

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
          'studio-top': createElement('studio-top'),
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
          VocalAnalyzerStudio: {{
            render() {{ if (config.buildSummaryThrows) throw new Error('summary boom'); }},
            clear() {{}},
            setReanalyze() {{}},
          }},
        }};
        const studio = window.VocalAnalyzerStudio;
        function element(id) {{return document.getElementById(id);}}
        const mainContent = elements['main-content'];
        let focusBackAfterRender = false;
        const shell = {{ focusBack() {{}} }};
        const noticeCalls = [];
        const notices = {{
          missingParts(lines) {{ noticeCalls.push(['missingParts', lines]); }},
          problem(title, caption) {{ noticeCalls.push(['problem', title, caption]); }},
        }};
        // The reading's playback (playback.ts): it shows the report's timeline and transcript and
        // returns the warnings for the parts it could not show.
        const playbackShowArgs = [];
        const playback = {{
          show(result) {{ playbackShowArgs.push(result); return config.playbackWarnings ?? []; }},
        }};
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

        (async () => {{
          await renderResultPayload((await (await fetch()).json()).result);
          console.log(JSON.stringify({{
            mainContentHidden: mainContent.classList.contains('hidden'),
            playbackShowArgs,
            notices: noticeCalls,
            studioTopText: elements['studio-top'].textContent,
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
