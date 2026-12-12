import vm from 'node:vm';
import { build } from 'esbuild';

const bundles = new Map();
export async function moduleCode(entry, dependencies = {}) {
  const key = entry + Object.keys(dependencies).join();
  if (!bundles.has(key))
    bundles.set(
      key,
      build({
        entryPoints: [entry],
        bundle: true,
        format: 'iife',
        globalName: 'subject',
        write: false,
        plugins: [
          {
            name: 'injected-adapters',
            setup(builder) {
              for (const [path, contents] of Object.entries(dependencies)) {
                builder.onResolve(
                  { filter: new RegExp(path.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '$') },
                  (args) => ({ path: args.path, namespace: 'test' })
                );
                builder.onLoad({ filter: /.*/, namespace: 'test' }, (args) => {
                  if (args.path.endsWith(path)) return { contents, loader: 'js' };
                });
              }
            },
          },
        ],
      }).then((result) => result.outputFiles[0].text)
    );
  return bundles.get(key);
}
export const tick = () => new Promise((resolve) => setImmediate(resolve));
export const listeners = () => {
  const handlers = new Map();
  return {
    addEventListener(name, fn) {
      handlers.set(name, fn);
    },
    removeEventListener(name) {
      handlers.delete(name);
    },
    emit(name) {
      handlers.get(name)?.();
    },
  };
};
// `liveMaxSeconds` defaults to the installed app's 600 s.
export async function microphone({
  autoStart = true,
  sampleRate = 48000,
  resume = async () => {},
  isOpen = () => true,
  liveMaxSeconds = 600,
} = {}) {
  const timers = new Map();
  let timerId = 0;
  let resumeCount = 0;
  let stopped = 0;
  let event;
  let worklet;
  let context;
  const sent = [];
  const controls = [];
  const track = {
    stop() {
      stopped++;
    },
    getSettings: () => ({ deviceId: 'mic' }),
    onended: null,
  };
  const stream = { getTracks: () => [track], getAudioTracks: () => [track] };
  class Context {
    constructor() {
      context = this;
      this.sampleRate = sampleRate;
      this.state = 'suspended';
      this.destination = {};
      this.audioWorklet = { addModule: async () => {} };
    }
    createMediaStreamSource() {
      return { connect() {}, disconnect() {} };
    }
    createGain() {
      return {
        gain: { value: 1 },
        connect(target) {
          return target;
        },
        disconnect() {},
      };
    }
    async resume() {
      resumeCount++;
      await resume();
      this.state = 'running';
      this.onstatechange?.();
    }
    async close() {
      this.state = 'closed';
    }
  }
  class Worklet {
    constructor() {
      worklet = this;
      this.port = {
        onmessage: null,
        postMessage(message) {
          controls.push(message);
        },
      };
    }
    connect(target) {
      return target;
    }
    disconnect() {}
  }
  const sandbox = {
    console,
    Error,
    DOMException,
    ArrayBuffer,
    Float32Array,
    AudioContext: Context,
    AudioWorkletNode: Worklet,
    document: { ...listeners(), visibilityState: 'visible' },
    navigator: {
      mediaDevices: {
        ...listeners(),
        getUserMedia: async () => stream,
        enumerateDevices: async () => [{ kind: 'audioinput', deviceId: 'mic' }],
      },
    },
    location: { hostname: 'localhost' },
    isSecureContext: true,
    setTimeout(fn, delay) {
      const id = ++timerId;
      timers.set(id, { fn, delay });
      return id;
    },
    clearTimeout(id) {
      timers.delete(id);
    },
    __application: {
      getCapabilities: async () => ({ liveMaxSeconds }),
      startLive(config, callback) {
        event = callback;
        if (autoStart) queueMicrotask(() => callback({ type: 'started', config }));
        return {
          isOpen,
          sendAudio: (buffer) => sent.push(buffer),
          stop() {
            controls.push('stop');
          },
          discard() {
            if (!isOpen()) throw new Error('connection is not open');
            controls.push('discard');
            callback({ type: 'discarded' });
          },
          close() {
            controls.push('close');
          },
        };
      },
    },
  };
  sandbox.window = sandbox;
  vm.runInNewContext(
    await moduleCode('web/app/realtime-client.ts', {
      './application/bootstrap': 'export const application = globalThis.__application;',
      './mic-capture-worklet.ts?worker&url': 'export default "worklet.js";',
    }),
    sandbox
  );
  const pcm = (sequence = 0, startFrame = 0, frameCount = 2) =>
    worklet.port.onmessage({
      data: {
        type: 'pcm',
        buffer: new Float32Array(frameCount).fill(0.1).buffer,
        sequence,
        startFrame,
        frameCount,
        sampleRate,
      },
    });
  return {
    pcm,
    async start(client) {
      const starting = client.start();
      await tick();
      pcm();
      await starting;
    },
    api: sandbox.subject,
    sandbox,
    controls,
    sent,
    timers,
    track,
    event: (data) => event(data),
    worklet: () => worklet,
    context: () => context,
    resumed: () => resumeCount,
    stopped: () => stopped,
  };
}
