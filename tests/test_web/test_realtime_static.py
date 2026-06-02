"""Static/integration coverage for realtime browser assets."""

from __future__ import annotations

import json
import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vocal_analyzer.web.app import create_app

STATIC_DIR = Path("src/vocal_analyzer/web/static")


@pytest.mark.parametrize(
    "asset",
    [
        "mic-capture-worklet.js",
        "realtime-client.js",
        "realtime-dashboard.js",
    ],
)
def test_realtime_static_assets_are_served(asset: str) -> None:
    with TestClient(create_app()) as client:
        response = client.get(f"/{asset}")

    assert response.status_code == 200
    assert response.text


def test_realtime_static_assets_are_referenced_in_load_order() -> None:
    html = (STATIC_DIR / "index.html").read_text()

    assert 'src="realtime-client.js"' in html
    assert 'src="realtime-dashboard.js"' in html
    assert html.index('src="realtime-client.js"') < html.index('src="realtime-dashboard.js"')
    assert html.index('src="realtime-dashboard.js"') < html.index('src="app.js"')


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required")
def test_api_client_generates_same_origin_realtime_websocket_url() -> None:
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
          ws: window.apiClient.realtimeWebSocket(),
          upload: window.apiClient.uploadAnalysis(),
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

    assert result["ws"] == "wss://localhost:8642/api/v1/realtime/ws"
    assert result["upload"] == "/api/v1/jobs"


def test_upload_only_flow_remains_referenced() -> None:
    source = (STATIC_DIR / "app.js").read_text()

    assert "uploadBtn.addEventListener('click', triggerUpload)" in source
    assert "emptyUploadBtn.addEventListener('click', triggerUpload)" in source
    assert "window.apiClient.uploadAnalysis()" in source
    assert "appendSettingsToFormData(formData)" in source


def test_mobile_header_controls_have_realtime_overflow_guard() -> None:
    source = (STATIC_DIR / "app.css").read_text()

    assert "@media (max-width: 620px)" in source
    assert ".header {" in source
    assert "flex-wrap: wrap;" in source
    assert ".upload-area {" in source
    assert "flex: 1 1 100%;" in source
    assert ".status-text {" in source
    assert "overflow-wrap: anywhere;" in source


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required")
def test_realtime_dashboard_discard_clears_readouts_and_ignores_late_packets() -> None:
    source = (STATIC_DIR / "realtime-dashboard.js").read_text()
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


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required")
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
    source = (STATIC_DIR / "realtime-client.js").read_text()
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
                socket.onmessage({ data: JSON.stringify({ type: 'started' }) });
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
            location: { protocol: 'https:', host: 'localhost', hostname: 'localhost' },
            AudioContext: FakeAudioContext,
            AudioWorkletNode: AudioWorkletNode,
            WebSocket: WebSocket,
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
    script = harness.replace("__SOURCE__", source)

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


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required")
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


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required")
def test_realtime_client_resumes_suspended_audio_context() -> None:
    """A suspended AudioContext must be resumed, or the worklet never captures audio."""
    source = (STATIC_DIR / "realtime-client.js").read_text()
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
                socket.onmessage({ data: JSON.stringify({ type: 'started' }) });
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
            location: { protocol: 'https:', host: 'localhost', hostname: 'localhost' },
            AudioContext: FakeAudioContext,
            AudioWorkletNode: AudioWorkletNode,
            WebSocket: WebSocket,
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
    script = harness.replace("__SOURCE__", source)

    completed = subprocess.run(
        ["node", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        cwd=Path.cwd(),
    )
    result = json.loads(completed.stdout)

    assert result == {"resumeCalls": 1, "state": "running"}
