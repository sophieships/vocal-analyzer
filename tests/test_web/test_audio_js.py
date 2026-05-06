"""Targeted regression tests for audio.js error-handling behavior."""

from __future__ import annotations

import json
import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest

AUDIO_JS_PATH = Path("src/vocal_analyzer/web/static/audio.js")


def _extract_class_source(source: str, class_name: str) -> str:
    signature = f"class {class_name}"
    start = source.index(signature)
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

    raise ValueError(f"Could not extract class body for: {signature}")


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend JS tests")
def test_audio_load_error_preserves_format_specific_message_across_teardown() -> None:
    """Real media errors must not be mis-labelled as timeouts after teardown.

    Regression for PR #89 second-review Important #1: the onError handler
    calls removeAttribute('src') + load() to detach the in-flight request
    before rejecting. But per HTML spec, load() resets the media element's
    error state to null, so reading this._audio.error AFTER teardown
    returns null and _formatMediaError() falls through to its "timed out"
    fallback — mis-labelling every real media failure (network, decode,
    format) as a timeout in the user-facing error.

    The fix: snapshot _formatMediaError() BEFORE teardown. This test pins
    that ordering. It simulates a MediaError with code=4 (format not
    supported), fires the error event, and asserts the rejection message
    is the format-specific string, not the timeout fallback.
    """
    source = AUDIO_JS_PATH.read_text()
    class_source = _extract_class_source(source, "AudioController")

    script = textwrap.dedent(
        f"""
        // Stub the globals AudioController expects.
        global.requestAnimationFrame = () => 0;
        global.cancelAnimationFrame = () => {{}};

        // Fake HTMLAudioElement that lets us drive the error/cleanup path
        // deterministically. Tracks whether load() has been called (which
        // would reset error to null in a real browser) so the test can
        // assert the snapshot-before-teardown ordering.
        class FakeAudio {{
          constructor() {{
            this._listeners = {{}};
            this.error = null;
            this._loadCalls = 0;
            this.duration = 0;
            this.currentTime = 0;
            this.playbackRate = 1;
            this.src = '';
            this.crossOrigin = null;
          }}
          addEventListener(name, fn) {{
            (this._listeners[name] ||= []).push(fn);
          }}
          removeEventListener(name, fn) {{
            const arr = this._listeners[name] || [];
            const idx = arr.indexOf(fn);
            if (idx >= 0) arr.splice(idx, 1);
          }}
          removeAttribute(name) {{
            if (name === 'src') this.src = '';
          }}
          load() {{
            this._loadCalls += 1;
            // Per HTML spec, load() resets error state. A broken
            // implementation that reads error AFTER load() will see null.
            this.error = null;
          }}
          async play() {{ return undefined; }}
          pause() {{}}
          fire(event) {{
            for (const fn of this._listeners[event] || []) fn();
          }}
        }}

        global.Audio = FakeAudio;

        {class_source}

        const controller = new AudioController();
        const fake = controller._audio;

        // Simulate a format-not-supported error (MediaError.code === 4).
        // The fake error uses a plain object shape matching browser MediaError.
        const loadPromise = controller.load('/api/v1/jobs/fake/audio', 99999);

        // Set the error BEFORE firing the event — this is what the browser
        // does for real media failures.
        fake.error = {{ code: 4, message: 'unsupported codec' }};
        fake.fire('error');

        loadPromise.then(
          () => {{
            console.log(JSON.stringify({{ rejected: false }}));
          }},
          (err) => {{
            console.log(JSON.stringify({{
              rejected: true,
              message: err.message,
              loadCallsAfterError: fake._loadCalls,
            }}));
          }},
        );
        """
    )

    completed = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        check=True,
    )
    result = json.loads(completed.stdout.strip())

    assert result["rejected"] is True
    # The message MUST reflect the specific format-not-supported error
    # (code 4), not the generic "timed out" fallback that _formatMediaError
    # returns when it can't read the error code.
    assert "format is not supported" in result["message"], (
        f"Expected format-specific error message but got: {result['message']!r}. "
        "This indicates _formatMediaError() was called AFTER teardown reset "
        "the error state — the regression from PR #89 second review."
    )
    assert "unsupported codec" in result["message"], (
        "Expected the MediaError.message detail to be preserved in the "
        "rejection."
    )
    assert "timed out" not in result["message"], (
        "Error message must not contain 'timed out' — that's the fallback "
        "string _formatMediaError() returns when error is null, which "
        "would indicate the snapshot-before-teardown ordering was broken."
    )
    # Teardown must still have happened — we want the snapshot AND the abort.
    assert result["loadCallsAfterError"] >= 2, (
        "Expected load() to be called at least twice (initial load + "
        "teardown abort). Got {}".format(result["loadCallsAfterError"])
    )


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend JS tests")
def test_audio_load_resolves_on_loadedmetadata_without_waiting_for_canplay() -> None:
    """Metadata is enough for duration/seeking; canplay can lag on long WAVs."""
    source = AUDIO_JS_PATH.read_text()
    class_source = _extract_class_source(source, "AudioController")

    script = textwrap.dedent(
        f"""
        global.requestAnimationFrame = () => 0;
        global.cancelAnimationFrame = () => {{}};

        class FakeAudio {{
          constructor() {{
            this._listeners = {{}};
            this.error = null;
            this.duration = 347.5;
            this.currentTime = 0;
            this.playbackRate = 1;
            this.src = '';
            this.crossOrigin = null;
          }}
          addEventListener(name, fn) {{
            (this._listeners[name] ||= []).push(fn);
          }}
          removeEventListener(name, fn) {{
            const arr = this._listeners[name] || [];
            const idx = arr.indexOf(fn);
            if (idx >= 0) arr.splice(idx, 1);
          }}
          removeAttribute(name) {{
            if (name === 'src') this.src = '';
          }}
          load() {{}}
          async play() {{ return undefined; }}
          pause() {{}}
          fire(event) {{
            for (const fn of this._listeners[event] || []) fn();
          }}
        }}

        global.Audio = FakeAudio;

        {class_source}

        const controller = new AudioController();
        const fake = controller._audio;
        const loadPromise = controller.load('/api/v1/jobs/fake/audio', 99999);
        fake.fire('loadedmetadata');

        loadPromise.then(
          () => {{
            console.log(JSON.stringify({{
              resolved: true,
              duration: controller.duration,
              canplayListeners: (fake._listeners.canplay || []).length,
            }}));
          }},
          (err) => {{
            console.log(JSON.stringify({{
              resolved: false,
              message: err.message,
            }}));
          }},
        );
        """
    )

    completed = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        check=True,
    )
    result = json.loads(completed.stdout.strip())

    assert result["resolved"] is True
    assert result["duration"] == 347.5
    assert result["canplayListeners"] == 0
