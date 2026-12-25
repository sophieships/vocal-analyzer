// The microphone the Practice harnesses give a jsdom window.

import { deferred } from './practice_flow_fixture.mjs';

// A browser that can capture: `mic.permission` is what the Permissions API reports ('prompt',
// 'granted' or 'denied'); getUserMedia records each request's constraints in `mic.requests`,
// throws an Error named `mic.refuse` when set, waits on `mic.hold` when set, gives each request its own
// deferred in `mic.holds` when that is an array, and turns the permission to granted when it succeeds. Inputs list as `mic.devices`, unnamed until the
// permission is granted. The idle level reads a constant `mic.amplitude` from each frame the case
// runs from `mic.frames`. Every track opened is kept in `mic.tracks`, with the index of its request.
// `mic.changed()` is the browser's `devicechange` event. A track's `onended` is the handler the page set.
export function installMicrophone(window, mic) {
  Object.assign(mic, { requests: [], tracks: [], frames: [], ...mic });
  Object.defineProperty(window, 'isSecureContext', { configurable: true, value: true });
  Object.defineProperty(window.document, 'visibilityState', {
    configurable: true,
    get: () => 'visible',
  });
  Object.defineProperty(window.navigator, 'mediaDevices', {
    configurable: true,
    value: {
      async getUserMedia(constraints) {
        const request = mic.requests.push(JSON.parse(JSON.stringify(constraints))) - 1;
        if (mic.hold) await mic.hold.promise;
        if (mic.holds) {
          const held = deferred();
          mic.holds.push(held);
          await held.promise;
        }
        if (mic.refuse) throw Object.assign(new window.Error(mic.refuse), { name: mic.refuse });
        mic.permission = 'granted';
        const deviceId = mic.opens ?? constraints.audio.deviceId?.ideal ?? 'default';
        const device = mic.devices.find((listed) => listed.deviceId === deviceId);
        const track = {
          request,
          label: device?.label,
          getSettings: () => ({ deviceId, groupId: device?.groupId }),
          stopped: false,
          stop() {
            this.stopped = true;
          },
        };
        mic.tracks.push(track);
        return { getTracks: () => [track], getAudioTracks: () => [track] };
      },
      async enumerateDevices() {
        return mic.devices.map((device) =>
          mic.permission === 'granted' ? device : { ...device, deviceId: '', label: '' }
        );
      },
      addEventListener(type, listener) {
        if (type === 'devicechange') mic.changed = listener;
      },
    },
  });
  Object.defineProperty(window.navigator, 'permissions', {
    configurable: true,
    value: {
      query: async () => ({ state: mic.permission }),
    },
  });
  window.AudioWorkletNode = class {};
  window.AudioContext = class {
    createAnalyser() {
      return { fftSize: 0, getFloatTimeDomainData: (samples) => samples.fill(mic.amplitude) };
    }
    createMediaStreamSource() {
      return { connect() {} };
    }
    close() {
      return Promise.resolve();
    }
  };
  window.requestAnimationFrame = (callback) => mic.frames.push(callback);
  window.cancelAnimationFrame = (id) => {
    mic.frames[id - 1] = null;
  };
}
