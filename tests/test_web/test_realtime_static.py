"""Static/integration coverage for realtime browser assets."""

from __future__ import annotations

import json
import re
import subprocess
import textwrap
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vocal_analyzer.web.app import create_app

STATIC_DIR = Path("src/vocal_analyzer/web/static")


def test_realtime_capture_worklet_is_served() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/mic-capture-worklet.js")

    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]
    assert response.text


def test_realtime_application_entrypoint_is_served() -> None:
    with TestClient(create_app()) as client:
        shell = client.get("/")
        assert shell.status_code == 200
        entries = re.findall(
            r'<script\b(?=[^>]*\btype="module")[^>]*\bsrc="([^"?#]+\.js)"',
            shell.text,
        )
        assert entries
        for path in entries:
            response = client.get(path)
            assert response.status_code == 200, path
            assert "javascript" in response.headers["content-type"], path
            assert response.text, path


@pytest.mark.requires_node
def test_api_client_exposes_upload_and_exercise_operations() -> None:
    source = (STATIC_DIR / "api-client.js").read_text()
    script = textwrap.dedent(
        f"""
        globalThis.window = {{
          location: {{
            protocol: 'https:',
            host: 'localhost:8642',
          }},
        }};
        {source}
        console.log(JSON.stringify({{
          upload: window.apiClient.uploadAnalysis(),
          exercises: window.apiClient.listExercises(),
        }}));
        """
    )

    completed = subprocess.run(
        ["node", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        cwd=Path.cwd(),
    )
    result = json.loads(completed.stdout)

    assert result["upload"] == "/api/v1/jobs"
    assert result["exercises"] == "/api/v1/exercises"


def test_realtime_exercise_controls_are_rendered_and_styled() -> None:
    html = (STATIC_DIR / "index.html").read_text()
    css = (STATIC_DIR / "app.css").read_text()
    dashboard = (STATIC_DIR / "realtime-dashboard.js").read_text()

    assert 'id="realtime-exercise-select"' in html
    assert 'id="realtime-exercise-score"' in html
    assert 'id="realtime-exercise-detail"' in html
    assert ".realtime-exercise-select" in css
    assert "config.exercise = activeExercise" in dashboard


@pytest.mark.requires_node
def test_realtime_dashboard_discard_clears_readouts_and_ignores_late_packets() -> None:
    source = ((STATIC_DIR / "practice-logic.js").read_text()
              + (STATIC_DIR / "realtime-dashboard.js").read_text())
    script = textwrap.dedent(
        f"""
        const elements = new Map();
        function makeElement(id) {{
          const classes = new Set();
          return {{
            id,
            disabled: false,
            textContent: '',
            style: {{}},
            classList: {{
              toggle(name, enabled) {{
                if (enabled) classes.add(name);
                else classes.delete(name);
              }},
              remove(name) {{
                classes.delete(name);
              }},
              contains(name) {{
                return classes.has(name);
              }},
            }},
            addEventListener() {{}},
          }};
        }}

        [
          'realtime-panel',
          'live-mode-btn',
          'realtime-start-btn',
          'realtime-stop-btn',
          'realtime-discard-btn',
          'realtime-status',
          'realtime-level-fill',
          'realtime-level-value',
          'realtime-pitch-value',
          'realtime-voicing-value',
          'realtime-rolling-value',
          'realtime-rolling-detail',
          'realtime-backpressure-value',
          'realtime-clipping-value',
          'realtime-resonance-panel',
          'realtime-f1-value',
          'realtime-f2-value',
          'realtime-dispersion-value',
        ].forEach((id) => elements.set(id, makeElement(id)));

        globalThis.window = globalThis;
        globalThis.document = {{
          getElementById(id) {{
            return elements.get(id) || null;
          }},
        }};
        globalThis.requestAnimationFrame = (callback) => callback();
        globalThis.VocalAnalyzerApp = {{
          beginRealtimePreview() {{}},
          getRealtimeConfig() {{
            return {{}};
          }},
          setStatus(message) {{
            elements.get('realtime-status').appStatus = message;
          }},
        }};

        let discardCalls = 0;
        globalThis.RealtimeClient = {{
          isSupported() {{
            return {{ ok: true }};
          }},
          create(callbacks) {{
            return {{
              start: async () => {{}},
              discard() {{
                discardCalls += 1;
                callbacks.onPacket({{
                  input: {{ peak: 0.9, clipping_fraction: 0 }},
                  frame: {{
                    voiced: true,
                    f0_hz: 440,
                    peak_dbfs: -3,
                    confidence: 'high',
                  }},
                  status: {{}},
                }});
                callbacks.onDiscarded();
              }},
            }};
          }},
        }};

        {source}

        const dashboard = window.RealtimeDashboard.init();
        (async () => {{
          await dashboard.start();
          dashboard.renderPacket({{
            input: {{ peak: 0.4, clipping_fraction: 0 }},
            frame: {{
              voiced: true,
              f0_hz: 180,
              peak_dbfs: -9,
              confidence: 'moderate',
            }},
            status: {{ dropped_packets: 2, dropped_samples: 640 }},
          }});
          const beforeDiscard = {{
            voicing: elements.get('realtime-voicing-value').textContent,
            title: elements.get('realtime-voicing-value').title,
            backpressure: elements.get('realtime-backpressure-value').textContent,
          }};
          dashboard.discard();
          console.log(JSON.stringify({{
            beforeDiscard,
            pitch: elements.get('realtime-pitch-value').textContent,
            voicing: elements.get('realtime-voicing-value').textContent,
            level: elements.get('realtime-level-value').textContent,
            status: elements.get('realtime-status').textContent,
            discardCalls,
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
    result = json.loads(completed.stdout)

    assert result == {
        "beforeDiscard": {
            "voicing": "voiced",
            "title": "moderate confidence",
            "backpressure": "dropping stale audio (2 packets, 640 samples dropped)",
        },
        "pitch": "-- Hz",
        "voicing": "idle",
        "level": "-inf dBFS",
        "status": "Live preview discarded.",
        "discardCalls": 1,
    }


@pytest.mark.requires_node
def test_realtime_dashboard_exercise_slot_says_recording_while_running() -> None:
    """With no exercise selected the exercise slot used to read "live preview"
    for the whole take — even while a session recorded. The idle label is
    derived from the transport now: "recording" while running, "live preview"
    once torn down (discard resets running state before the readouts)."""
    source = ((STATIC_DIR / "practice-logic.js").read_text()
              + (STATIC_DIR / "realtime-dashboard.js").read_text())
    script = textwrap.dedent(
        f"""
        const elements = new Map();
        function makeElement(id) {{
          const classes = new Set();
          return {{
            id,
            disabled: false,
            value: '',
            textContent: '',
            title: '',
            style: {{}},
            classList: {{
              toggle(name, enabled) {{
                if (enabled) classes.add(name);
                else classes.delete(name);
              }},
              remove(name) {{
                classes.delete(name);
              }},
              contains(name) {{
                return classes.has(name);
              }},
            }},
            addEventListener() {{}},
          }};
        }}

        [
          'realtime-panel',
          'live-mode-btn',
          'realtime-start-btn',
          'realtime-stop-btn',
          'realtime-discard-btn',
          'realtime-status',
          'realtime-level-fill',
          'realtime-level-value',
          'realtime-pitch-value',
          'realtime-voicing-value',
          'realtime-rolling-value',
          'realtime-rolling-detail',
          'realtime-backpressure-value',
          'realtime-clipping-value',
          'realtime-resonance-panel',
          'realtime-f1-value',
          'realtime-f2-value',
          'realtime-dispersion-value',
          'realtime-exercise-select',
          'realtime-exercise-score',
          'realtime-exercise-detail',
        ].forEach((id) => elements.set(id, makeElement(id)));

        globalThis.window = globalThis;
        globalThis.document = {{
          getElementById(id) {{
            return elements.get(id) || null;
          }},
        }};
        globalThis.requestAnimationFrame = (callback) => callback();
        globalThis.VocalAnalyzerApp = {{
          beginRealtimePreview() {{}},
          getRealtimeConfig() {{
            return {{}};
          }},
          setStatus() {{}},
        }};

        globalThis.RealtimeClient = {{
          isSupported() {{
            return {{ ok: true }};
          }},
          create(callbacks) {{
            return {{
              start: async () => {{}},
              discard() {{
                callbacks.onDiscarded();
              }},
            }};
          }},
        }};

        {source}

        const dashboard = window.RealtimeDashboard.init();
        const detail = () => elements.get('realtime-exercise-detail').textContent;
        (async () => {{
          const idle = detail();
          await dashboard.start();
          const afterStart = detail();
          dashboard.renderPacket({{
            input: {{ peak: 0.4, clipping_fraction: 0 }},
            frame: {{
              voiced: true,
              f0_hz: 180,
              peak_dbfs: -9,
              confidence: 'moderate',
            }},
            status: {{}},
          }});
          const whileRunning = detail();
          dashboard.discard();
          console.log(JSON.stringify({{
            idle,
            afterStart,
            whileRunning,
            afterDiscard: detail(),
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
    result = json.loads(completed.stdout)

    assert result == {
        "idle": "",
        "afterStart": "recording",
        "whileRunning": "recording",
        "afterDiscard": "live preview",
    }


@pytest.mark.requires_node
def test_realtime_dashboard_locks_exercise_selector_while_running() -> None:
    source = ((STATIC_DIR / "practice-logic.js").read_text()
              + (STATIC_DIR / "realtime-dashboard.js").read_text())
    script = textwrap.dedent(
        f"""
        const elements = new Map();
        function makeElement(id) {{
          const classes = new Set();
          return {{
            id,
            disabled: false,
            value: '',
            textContent: '',
            title: '',
            style: {{}},
            classList: {{
              toggle(name, enabled) {{
                if (enabled) classes.add(name);
                else classes.delete(name);
              }},
              remove(name) {{
                classes.delete(name);
              }},
            }},
            addEventListener() {{}},
          }};
        }}

        [
          'realtime-panel',
          'live-mode-btn',
          'realtime-start-btn',
          'realtime-stop-btn',
          'realtime-discard-btn',
          'realtime-status',
          'realtime-level-fill',
          'realtime-level-value',
          'realtime-pitch-value',
          'realtime-voicing-value',
          'realtime-rolling-value',
          'realtime-rolling-detail',
          'realtime-backpressure-value',
          'realtime-clipping-value',
          'realtime-resonance-panel',
          'realtime-f1-value',
          'realtime-f2-value',
          'realtime-dispersion-value',
          'realtime-exercise-select',
          'realtime-exercise-score',
          'realtime-exercise-detail',
        ].forEach((id) => elements.set(id, makeElement(id)));

        globalThis.window = globalThis;
        globalThis.document = {{
          getElementById(id) {{
            return elements.get(id) || null;
          }},
        }};
        globalThis.requestAnimationFrame = (callback) => callback();
        globalThis.VocalAnalyzerApp = {{
          beginRealtimePreview() {{}},
          getRealtimeConfig() {{
            return {{}};
          }},
          setStatus() {{}},
        }};

        let discardCalls = 0;
        globalThis.RealtimeClient = {{
          isSupported() {{
            return {{ ok: true }};
          }},
          create() {{
            return {{
              start: async () => {{}},
              discard() {{
                discardCalls += 1;
              }},
            }};
          }},
        }};

        {source}

        const dashboard = window.RealtimeDashboard.init();
        (async () => {{
          await dashboard.start();
          const disabledWhileRunning = elements.get('realtime-exercise-select').disabled;
          dashboard.discard();
          console.log(JSON.stringify({{
            disabledWhileRunning,
            disabledAfterDiscard: elements.get('realtime-exercise-select').disabled,
            discardCalls,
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
    result = json.loads(completed.stdout)

    assert result == {
        "disabledWhileRunning": True,
        "disabledAfterDiscard": False,
        "discardCalls": 1,
    }


@pytest.mark.requires_node
def test_realtime_dashboard_sends_selected_exercise_and_summarizes_session() -> None:
    source = ((STATIC_DIR / "practice-logic.js").read_text()
              + (STATIC_DIR / "realtime-dashboard.js").read_text())
    script = textwrap.dedent(
        f"""
        const elements = new Map();
        function makeElement(id) {{
          const classes = new Set();
          return {{
            id,
            disabled: false,
            value: '',
            textContent: '',
            title: '',
            style: {{}},
            options: [],
            appendChild(child) {{
              this.options.push(child);
            }},
            remove(index) {{
              this.options.splice(index, 1);
            }},
            classList: {{
              toggle(name, enabled) {{
                if (enabled) classes.add(name);
                else classes.delete(name);
              }},
              remove(name) {{
                classes.delete(name);
              }},
              contains(name) {{
                return classes.has(name);
              }},
            }},
            addEventListener() {{}},
          }};
        }}

        [
          'realtime-panel',
          'live-mode-btn',
          'realtime-start-btn',
          'realtime-stop-btn',
          'realtime-discard-btn',
          'realtime-status',
          'realtime-level-fill',
          'realtime-level-value',
          'realtime-pitch-value',
          'realtime-voicing-value',
          'realtime-rolling-value',
          'realtime-rolling-detail',
          'realtime-backpressure-value',
          'realtime-clipping-value',
          'realtime-resonance-panel',
          'realtime-f1-value',
          'realtime-f2-value',
          'realtime-dispersion-value',
          'realtime-exercise-select',
          'realtime-exercise-score',
          'realtime-exercise-detail',
        ].forEach((id) => elements.set(id, makeElement(id)));
        elements.get('realtime-exercise-select').options.push({{
          value: '',
          textContent: 'Live preview',
        }});

        globalThis.window = globalThis;
        globalThis.document = {{
          getElementById(id) {{
            return elements.get(id) || null;
          }},
          createElement(tagName) {{
            return {{ tagName, value: '', textContent: '' }};
          }},
        }};
        globalThis.requestAnimationFrame = (callback) => callback();
        globalThis.apiClient = {{
          listExercises() {{
            return '/api/v1/exercises';
          }},
        }};
        globalThis.fetch = async () => ({{
          ok: true,
          json: async () => ({{
            items: [{{
              id: 'constant-pitch',
              title: 'Constant Pitch',
              schema_version: 'exercise-definition-v1',
              kind: 'constant_pitch',
              metric: 'pitch_hz',
              duration_s: 8,
              tolerance: 12,
              targets: [
                {{ time_s: 0, value: 180 }},
                {{ time_s: 8, value: 180 }},
              ],
              summary: 'Hold steady.',
            }}],
          }}),
        }});
        globalThis.VocalAnalyzerApp = {{
          beginRealtimePreview() {{}},
          getRealtimeConfig() {{
            return {{ enabled_metrics: ['levels', 'pitch'] }};
          }},
          setStatus() {{}},
        }};

        let startConfig = null;
        let noSignalScore = null;
        let noSignalDetail = null;
        globalThis.RealtimeClient = {{
          isSupported() {{
            return {{ ok: true }};
          }},
          create(callbacks) {{
            return {{
              start: async (payload) => {{
                startConfig = payload.config;
                elements.get('realtime-exercise-select').value = '';
                callbacks.onPacket({{
                  input: {{ peak: 0.4, clipping_fraction: 0 }},
                  frame: {{ voiced: false, f0_hz: null, peak_dbfs: -9, confidence: 'low' }},
                  status: {{}},
                  exercise: {{
                    exercise_id: 'constant-pitch',
                    metric: 'pitch_hz',
                    observed_value: null,
                    target_value: 180,
                    error: null,
                    within_target: false,
                    score: 0,
                    reasons: ['live_preview', 'unvoiced'],
                  }},
                }});
                noSignalScore = elements.get('realtime-exercise-score').textContent;
                noSignalDetail = elements.get('realtime-exercise-detail').textContent;
                callbacks.onPacket({{
                  input: {{ peak: 0.4, clipping_fraction: 0 }},
                  frame: {{ voiced: true, f0_hz: 181, peak_dbfs: -9, confidence: 'high' }},
                  status: {{}},
                  exercise: {{
                    exercise_id: 'constant-pitch',
                    metric: 'pitch_hz',
                    observed_value: 181,
                    target_value: 180,
                    error: 1,
                    within_target: true,
                    score: 0.95,
                    reasons: ['live_preview', 'target_met'],
                  }},
                }});
                callbacks.onPacket({{
                  input: {{ peak: 0.4, clipping_fraction: 0 }},
                  frame: {{ voiced: true, f0_hz: 199, peak_dbfs: -9, confidence: 'high' }},
                  status: {{}},
                  exercise: {{
                    exercise_id: 'constant-pitch',
                    metric: 'pitch_hz',
                    observed_value: 199,
                    target_value: 180,
                    error: 19,
                    within_target: false,
                    score: 0.2,
                    reasons: ['live_preview', 'above_target'],
                  }},
                }});
                callbacks.onStopped(null);
              }},
            }};
          }},
        }};

        {source}

        const dashboard = window.RealtimeDashboard.init();
        (async () => {{
          await Promise.resolve();
          await Promise.resolve();
          await Promise.resolve();
          elements.get('realtime-exercise-select').value = 'constant-pitch';
          await dashboard.start();
          console.log(JSON.stringify({{
            selected: startConfig.exercise.id,
            options: elements.get('realtime-exercise-select').options.length,
            score: elements.get('realtime-exercise-score').textContent,
            detail: elements.get('realtime-exercise-detail').textContent,
            noSignalScore,
            noSignalDetail,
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
    result = json.loads(completed.stdout)

    assert result["selected"] == "constant-pitch"
    assert result["options"] == 2
    assert result["score"] == "0%"  # First voiced frame is excluded by the onset gate.
    assert "mean error 19.0" in result["detail"]
    assert result["noSignalScore"] == "--"
    assert result["noSignalDetail"] == "live_preview, unvoiced"


@pytest.mark.requires_node
def test_realtime_client_never_arms_a_session_the_consumer_already_stopped() -> None:
    """A stop() can race the server's started ack (the server answers start
    before it reads the stop). Two guards keep the crossing harmless: the
    'started' frame does not emit onStarted once a stop was requested (the
    consumer already tore its transport intent down — arming it flips a
    hidden surface live on a session that is stopping), and start()'s
    continuation stands down instead of wiring the mic and clobbering the
    'stopping' state back to 'running' (which silenced the stop's give-up
    timeout: it only fires while state is still 'stopping')."""
    source = (STATIC_DIR / "realtime-client.js").read_text()

    assert "if (!stopRequested) emit('onStarted', message.config || null);" in source
    start_body = source[source.index("async function start(") : source.index("function stop()")]
    open_socket = start_body.index("await openSocket(")
    assert start_body.index("if (stopRequested) return;", open_socket) > open_socket


def test_realtime_client_keeps_stop_hint_during_finalization() -> None:
    """The 30s "still running" hint must survive arming the 120s control timeout.

    ``stop()`` arms a 30s reassurance hint and a 120s give-up timeout. Because
    ``armControlTimeout`` clears any pending control timers first, the hint must
    be scheduled *after* the control timeout or it gets cancelled the instant it
    is set — leaving the user with no feedback during a long finalization.

    The browser globals are injected as closure parameters (``navigator``,
    ``WebSocket``, ``AudioWorkletNode``) and a fake ``window`` rather than
    assigned onto ``globalThis``: modern Node ships a read-only ``navigator``
    global that silently ignores reassignment.
    """
    harness = textwrap.dedent(
        """
        function FakeAudioContext() {
          this.sampleRate = 48000;
          this.destination = {};
          this.audioWorklet = { addModule: async () => {} };
        }
        FakeAudioContext.prototype.createMediaStreamSource = function () {
          return { connect() { return this; }, disconnect() {} };
        };
        FakeAudioContext.prototype.createGain = function () {
          return { gain: { value: 1 }, connect(target) { return target; }, disconnect() {} };
        };
        FakeAudioContext.prototype.close = function () { return Promise.resolve(); };

        function FakeAudioWorkletNode() {
          this.port = { onmessage: null, postMessage() {} };
          this.connect = (target) => target;
          this.disconnect = () => {};
        }

        // Microtask-driven WebSocket: completes the start handshake without timers.
        function FakeWebSocket(url, protocols) {
          const expected = 'vocal-auth.' + Buffer.from('secret café').toString('base64url');
          if (protocols.length !== 2 || protocols[0] !== 'vocal-realtime' ||
              protocols[1] !== expected) {
            throw new Error('Socket did not authenticate with the UTF-8 access key');
          }
          this.readyState = 1;
          this.binaryType = '';
          this.onopen = null;
          this.onerror = null;
          this.onmessage = null;
          this.onclose = null;
          const socket = this;
          Promise.resolve()
            .then(() => { if (socket.onopen) socket.onopen(); })
            .then(() => {
              if (socket.onmessage) {
                socket.onmessage({ data: JSON.stringify({ type: 'started', config: {} }) });
              }
            });
        }
        FakeWebSocket.OPEN = 1;
        FakeWebSocket.CONNECTING = 0;
        FakeWebSocket.CLOSED = 3;
        FakeWebSocket.prototype.send = function () {};
        FakeWebSocket.prototype.close = function () {
          this.readyState = 3;
          if (this.onclose) this.onclose();
        };

        const fakeNavigator = {
          mediaDevices: { getUserMedia: async () => ({ getTracks: () => [{ stop() {} }] }) },
        };

        (function (navigator, WebSocket, AudioWorkletNode) {
          let timerSeq = 0;
          const timers = new Map();
          const window = {
            isSecureContext: true,
            location: { origin: 'https://localhost', protocol: 'https:',
              host: 'localhost', hostname: 'localhost' },
            AudioContext: FakeAudioContext,
            AudioWorkletNode: AudioWorkletNode,
            WebSocket: WebSocket,
            vaAuthFetch: { getKey: () => 'secret café' },
            apiClient: { realtimeWebSocket: () => 'ws://localhost/test' },
            setTimeout: (fn, delay) => {
              const id = ++timerSeq;
              timers.set(id, { delay, fn, cleared: false });
              return id;
            },
            clearTimeout: (id) => {
              const timer = timers.get(id);
              if (timer) timer.cleared = true;
            },
          };
          const statuses = [];

          __SOURCE__

          (async () => {
            const client = window.RealtimeClient.create({
              onStatus: (message) => statuses.push(message),
              onError: (message) => statuses.push('ERR:' + message),
            });
            await client.start({ config: {} });
            const stateAfterStart = client.getState();
            client.stop();
            const stateAfterStop = client.getState();

            const hintTimers = [...timers.values()].filter(
              (timer) => timer.delay === 30000 && !timer.cleared
            );
            const hintScheduled = hintTimers.length === 1;
            if (hintScheduled) hintTimers[0].fn();

            console.log(JSON.stringify({
              stateAfterStart,
              stateAfterStop,
              hintScheduled,
              hintEmitted: statuses.includes(
                'Final analysis is still running. Keep this tab open or check History.'
              ),
              controlTimerScheduled: [...timers.values()].some(
                (timer) => timer.delay === 120000 && !timer.cleared
              ),
            }));
          })().catch((error) => {
            console.error(error);
            process.exit(1);
          });
        })(fakeNavigator, FakeWebSocket, FakeAudioWorkletNode);
        """
    )
    script = harness.replace("__SOURCE__", """
      eval(require(process.cwd() + '/node_modules/esbuild').buildSync({
        entryPoints: ['src/vocal_analyzer/web/static/realtime-client.js'],
        bundle: true, format: 'iife', platform: 'browser', write: false,
      }).outputFiles[0].text);
    """)

    completed = subprocess.run(
        ["node", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        cwd=Path.cwd(),
    )
    result = json.loads(completed.stdout)

    assert result == {
        "stateAfterStart": "running",
        "stateAfterStop": "stopping",
        "hintScheduled": True,
        "hintEmitted": True,
        "controlTimerScheduled": True,
    }


@pytest.mark.requires_node
def test_mic_capture_worklet_posts_pcm_buffer_in_message_data() -> None:
    """The worklet must put the PCM ArrayBuffer in the message data, not only the
    transfer list, or the client reads ``event.data.buffer`` as undefined and
    sends an invalid (text) frame the server rejects with a protocol error.
    """
    source = (STATIC_DIR / "mic-capture-worklet.js").read_text()
    script = textwrap.dedent(
        f"""
        globalThis.sampleRate = 48000;
        let registered = null;
        globalThis.registerProcessor = (_name, cls) => {{ registered = cls; }};
        const posted = [];
        globalThis.AudioWorkletProcessor = class {{
          constructor() {{
            this.port = {{
              postMessage: (data, transfer) => posted.push({{ data, transfer }}),
            }};
          }}
        }};

        {source}

        const processor = new registered({{ processorOptions: {{ packetDurationMs: 20 }} }});
        const packetFrames = Math.round(48000 * 20 / 1000);
        const quantum = 128;
        const block = new Float32Array(quantum).fill(0.5);
        for (let i = 0; i < Math.ceil(packetFrames / quantum) + 1; i += 1) {{
          processor.process([[block]]);
        }}

        const message = posted.find((entry) => entry.data && entry.data.type === 'pcm');
        console.log(JSON.stringify({{
          posted: posted.length > 0,
          frameCount: message ? message.data.frameCount : null,
          bufferInData: Boolean(message) && message.data.buffer instanceof ArrayBuffer,
          bufferTransferred:
            Boolean(message)
            && Array.isArray(message.transfer)
            && message.transfer.includes(message.data.buffer),
        }}));
        """
    )

    completed = subprocess.run(
        ["node", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        cwd=Path.cwd(),
    )
    result = json.loads(completed.stdout)

    assert result == {
        "posted": True,
        "frameCount": 960,
        "bufferInData": True,
        "bufferTransferred": True,
    }


@pytest.mark.requires_node
def test_realtime_client_resumes_suspended_audio_context() -> None:
    """A suspended AudioContext must be resumed, or the worklet never captures audio."""
    harness = textwrap.dedent(
        """
        let resumeCalls = 0;
        function FakeAudioContext() {
          this.sampleRate = 48000;
          this.state = 'suspended';
          this.destination = {};
          this.audioWorklet = { addModule: async () => {} };
        }
        FakeAudioContext.prototype.createMediaStreamSource = function () {
          return { connect() { return this; }, disconnect() {} };
        };
        FakeAudioContext.prototype.createGain = function () {
          return { gain: { value: 1 }, connect(target) { return target; }, disconnect() {} };
        };
        FakeAudioContext.prototype.close = function () { return Promise.resolve(); };
        FakeAudioContext.prototype.resume = function () {
          resumeCalls += 1;
          this.state = 'running';
          return Promise.resolve();
        };

        function FakeAudioWorkletNode() {
          this.port = { onmessage: null, postMessage() {} };
          this.connect = (target) => target;
          this.disconnect = () => {};
        }

        function FakeWebSocket() {
          this.readyState = 1;
          this.binaryType = '';
          this.onopen = null;
          this.onerror = null;
          this.onmessage = null;
          this.onclose = null;
          const socket = this;
          Promise.resolve()
            .then(() => { if (socket.onopen) socket.onopen(); })
            .then(() => {
              if (socket.onmessage) {
                socket.onmessage({ data: JSON.stringify({ type: 'started', config: {} }) });
              }
            });
        }
        FakeWebSocket.OPEN = 1;
        FakeWebSocket.CONNECTING = 0;
        FakeWebSocket.CLOSED = 3;
        FakeWebSocket.prototype.send = function () {};
        FakeWebSocket.prototype.close = function () {
          this.readyState = 3;
          if (this.onclose) this.onclose();
        };

        const fakeNavigator = {
          mediaDevices: { getUserMedia: async () => ({ getTracks: () => [{ stop() {} }] }) },
        };

        (function (navigator, WebSocket, AudioWorkletNode) {
          const window = {
            isSecureContext: true,
            location: { origin: 'https://localhost', protocol: 'https:',
              host: 'localhost', hostname: 'localhost' },
            AudioContext: FakeAudioContext,
            AudioWorkletNode: AudioWorkletNode,
            WebSocket: WebSocket,
            vaAuthFetch: { getKey: () => '' },
            apiClient: { realtimeWebSocket: () => 'ws://localhost/test' },
            setTimeout: () => 0,
            clearTimeout: () => {},
          };

          __SOURCE__

          (async () => {
            const client = window.RealtimeClient.create({
              onStatus: () => {},
              onError: () => {},
            });
            await client.start({ config: {} });
            console.log(JSON.stringify({ resumeCalls, state: client.getState() }));
          })().catch((error) => {
            console.error(error);
            process.exit(1);
          });
        })(fakeNavigator, FakeWebSocket, FakeAudioWorkletNode);
        """
    )
    script = harness.replace("__SOURCE__", """
      eval(require(process.cwd() + '/node_modules/esbuild').buildSync({
        entryPoints: ['src/vocal_analyzer/web/static/realtime-client.js'],
        bundle: true, format: 'iife', platform: 'browser', write: false,
      }).outputFiles[0].text);
    """)

    completed = subprocess.run(
        ["node", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        cwd=Path.cwd(),
    )
    result = json.loads(completed.stdout)

    assert result == {"resumeCalls": 1, "state": "running"}


@pytest.mark.requires_node
def test_realtime_client_emits_on_started_when_server_confirms() -> None:
    """The client must emit ``onStarted`` when the server's ``started`` frame lands.

    Practice keys its whole transport off this callback (enable Stop, start the
    session clock, block double-Start). Resolving the internal ``start()``
    promise alone is invisible to callbacks-only consumers, which left the
    surface permanently "not running".
    """
    harness = textwrap.dedent(
        """
        function FakeAudioContext() {
          this.sampleRate = 48000;
          this.state = 'running';
          this.destination = {};
          this.audioWorklet = { addModule: async () => {} };
        }
        FakeAudioContext.prototype.createMediaStreamSource = function () {
          return { connect() { return this; }, disconnect() {} };
        };
        FakeAudioContext.prototype.createGain = function () {
          return { gain: { value: 1 }, connect(target) { return target; }, disconnect() {} };
        };
        FakeAudioContext.prototype.close = function () { return Promise.resolve(); };

        function FakeAudioWorkletNode() {
          this.port = { onmessage: null, postMessage() {} };
          this.connect = (target) => target;
          this.disconnect = () => {};
        }

        function FakeWebSocket() {
          this.readyState = 1;
          this.binaryType = '';
          this.onopen = null;
          this.onerror = null;
          this.onmessage = null;
          this.onclose = null;
          const socket = this;
          Promise.resolve()
            .then(() => { if (socket.onopen) socket.onopen(); })
            .then(() => {
              if (socket.onmessage) {
                socket.onmessage({ data: JSON.stringify({
                  type: 'started',
                  config: { sample_rate_hz: 48000 },
                }) });
              }
            });
        }
        FakeWebSocket.OPEN = 1;
        FakeWebSocket.CONNECTING = 0;
        FakeWebSocket.CLOSED = 3;
        FakeWebSocket.prototype.send = function () {};
        FakeWebSocket.prototype.close = function () {
          this.readyState = 3;
          if (this.onclose) this.onclose();
        };

        const fakeNavigator = {
          mediaDevices: { getUserMedia: async () => ({ getTracks: () => [{ stop() {} }] }) },
        };

        (function (navigator, WebSocket, AudioWorkletNode) {
          const window = {
            isSecureContext: true,
            location: { origin: 'https://localhost', protocol: 'https:',
              host: 'localhost', hostname: 'localhost' },
            AudioContext: FakeAudioContext,
            AudioWorkletNode: AudioWorkletNode,
            WebSocket: WebSocket,
            vaAuthFetch: { getKey: () => '' },
            apiClient: { realtimeWebSocket: () => 'ws://localhost/test' },
            setTimeout: () => 0,
            clearTimeout: () => {},
          };
          const startedPayloads = [];

          __SOURCE__

          (async () => {
            const client = window.RealtimeClient.create({
              onStatus: () => {},
              onError: () => {},
              onStarted: (config) => startedPayloads.push(config),
            });
            await client.start({ config: {} });
            console.log(JSON.stringify({
              startedCount: startedPayloads.length,
              startedBeforeResolve: startedPayloads.length === 1,
              configSampleRate: startedPayloads[0] && startedPayloads[0].sample_rate_hz,
              state: client.getState(),
            }));
          })().catch((error) => {
            console.error(error);
            process.exit(1);
          });
        })(fakeNavigator, FakeWebSocket, FakeAudioWorkletNode);
        """
    )
    script = harness.replace("__SOURCE__", """
      eval(require(process.cwd() + '/node_modules/esbuild').buildSync({
        entryPoints: ['src/vocal_analyzer/web/static/realtime-client.js'],
        bundle: true, format: 'iife', platform: 'browser', write: false,
      }).outputFiles[0].text);
    """)

    completed = subprocess.run(
        ["node", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        cwd=Path.cwd(),
    )
    result = json.loads(completed.stdout)

    assert result == {
        "startedCount": 1,
        "startedBeforeResolve": True,
        "configSampleRate": 48000,
        "state": "running",
    }


@pytest.mark.requires_node
def test_realtime_client_fans_packet_batch_out_to_per_packet_callbacks() -> None:
    """A ``packet_batch`` frame must emit one ``onPacket`` per packet, in order.

    The server coalesces a drain's packets into a single frame; practice.js keys
    its readouts off per-packet ``onPacket`` calls, so the client has to unpack
    the batch back into individual callbacks without reordering or dropping any.
    """
    harness = textwrap.dedent(
        """
        function FakeAudioContext() {
          this.sampleRate = 48000;
          this.state = 'running';
          this.destination = {};
          this.audioWorklet = { addModule: async () => {} };
        }
        FakeAudioContext.prototype.createMediaStreamSource = function () {
          return { connect() { return this; }, disconnect() {} };
        };
        FakeAudioContext.prototype.createGain = function () {
          return { gain: { value: 1 }, connect(target) { return target; }, disconnect() {} };
        };
        FakeAudioContext.prototype.close = function () { return Promise.resolve(); };

        function FakeAudioWorkletNode() {
          this.port = { onmessage: null, postMessage() {} };
          this.connect = (target) => target;
          this.disconnect = () => {};
        }

        function FakeWebSocket() {
          this.readyState = 1;
          this.binaryType = '';
          this.onopen = null;
          this.onerror = null;
          this.onmessage = null;
          this.onclose = null;
          const socket = this;
          Promise.resolve()
            .then(() => { if (socket.onopen) socket.onopen(); })
            .then(() => {
              if (socket.onmessage) {
                socket.onmessage({ data: JSON.stringify({ type: 'started', config: {} }) });
              }
            })
            .then(() => {
              if (socket.onmessage) {
                socket.onmessage({ data: JSON.stringify({
                  type: 'packet_batch',
                  packets: [0, 1, 2].map(seq => ({
                    packet_index: seq, timestamp_s: seq / 50,
                    input: { sample_count: 320, duration_s: .02, rms: .1,
                      peak: .2, clipping_fraction: 0 },
                    frame: { seq, timestamp_s: seq / 50, duration_s: .02,
                      voiced: false, confidence: 'unavailable', f0_hz: null },
                  })),
                }) });
              }
            });
        }
        FakeWebSocket.OPEN = 1;
        FakeWebSocket.CONNECTING = 0;
        FakeWebSocket.CLOSED = 3;
        FakeWebSocket.prototype.send = function () {};
        FakeWebSocket.prototype.close = function () {
          this.readyState = 3;
          if (this.onclose) this.onclose();
        };

        const fakeNavigator = {
          mediaDevices: { getUserMedia: async () => ({ getTracks: () => [{ stop() {} }] }) },
        };

        (function (navigator, WebSocket, AudioWorkletNode) {
          const window = {
            isSecureContext: true,
            location: { origin: 'https://localhost', protocol: 'https:',
              host: 'localhost', hostname: 'localhost' },
            AudioContext: FakeAudioContext,
            AudioWorkletNode: AudioWorkletNode,
            WebSocket: WebSocket,
            vaAuthFetch: { getKey: () => '' },
            apiClient: { realtimeWebSocket: () => 'ws://localhost/test' },
            setTimeout: () => 0,
            clearTimeout: () => {},
          };
          const packets = [];

          __SOURCE__

          (async () => {
            const client = window.RealtimeClient.create({
              onStatus: () => {},
              onError: () => {},
              onPacket: (packet) => packets.push(packet),
            });
            await client.start({ config: {} });
            // Let the queued packet_batch message drain through the microtasks.
            await Promise.resolve();
            await Promise.resolve();
            await Promise.resolve();
            console.log(JSON.stringify({
              count: packets.length,
              order: packets.map((packet) => packet.frame.seq),
            }));
          })().catch((error) => {
            console.error(error);
            process.exit(1);
          });
        })(fakeNavigator, FakeWebSocket, FakeAudioWorkletNode);
        """
    )
    script = harness.replace("__SOURCE__", """
      eval(require(process.cwd() + '/node_modules/esbuild').buildSync({
        entryPoints: ['src/vocal_analyzer/web/static/realtime-client.js'],
        bundle: true, format: 'iife', platform: 'browser', write: false,
      }).outputFiles[0].text);
    """)

    completed = subprocess.run(
        ["node", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        cwd=Path.cwd(),
    )
    result = json.loads(completed.stdout)

    assert result == {"count": 3, "order": [0, 1, 2]}


def test_rolling_window_label_reads_from_config_not_a_hardcode() -> None:
    """The live "warming up" detail reports the rolling-window length. It must
    read the real value the session echoes (RealtimeConfig.rolling_window_s on
    `started`, and each packet's rolling.window_duration_s), not a hardcoded
    "2.0 s window" that would lie for a session started with another window."""
    source = ((STATIC_DIR / "practice-logic.js").read_text()
              + (STATIC_DIR / "realtime-dashboard.js").read_text())

    # The label is derived, and the two former hardcodes are gone.
    assert "function windowLabel()" in source
    assert "rollingWindowS.toFixed(1) + ' s window'" in source
    assert "'2.0 s window'" not in source
    # Both config sources feed it.
    assert "config.rolling_window_s" in source
    assert "rolling.window_duration_s" in source
    # The warming-up branches render the derived label.
    assert source.count("elements.rollingDetail.textContent = windowLabel();") == 2
