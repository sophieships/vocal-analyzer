import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { loadVocalCore } from '../../web/vocal-core/vocal-core';
import { IDBFactory } from 'fake-indexeddb';
import { memoryLocks } from './web-locks-fixture';
import type { BrowserApplication, BrowserContext } from '../../web/app/application/browser';
import { validate } from '../../web/app/application/contracts';
import { openBrowserStore } from '../../web/app/storage/store';
import type { BlobRepository } from '../../web/app/storage/blobs';

export const profileCore = () =>
  loadVocalCore(new WebAssembly.Module(readFileSync('web/vocal-core/vocal_core_wasm.wasm')));
export const agree = async () => true;
export async function starterLibrary() {
  const core = await profileCore();
  const request = JSON.stringify({ key: 'feminine_reference', pitches: [] });
  return validate('ExerciseLibrary', JSON.parse(core.exerciseLibraryJson(request)));
}
export const unexpectedTranscriptEdit: BrowserContext['editTranscript'] = async () =>
  assert.fail('This test saves no transcript edit.');
export const analyzeUntilStopped: BrowserContext['runtime']['analyze'] = async (
  _task,
  _progress,
  signal
) => {
  assert.ok(signal);
  return new Promise((_, reject) =>
    signal.addEventListener('abort', () => reject(new Error('stopped')), { once: true })
  );
};
export const report = validate('AnalysisReport', {
  analysis: {
    audio_info: {
      duration_seconds: 1,
      sample_rate: 16000,
      num_channels: 1,
      file_path: 'voice.wav',
    },
    pitch: {
      mean: 200,
      median: 200,
      min: 180,
      max: 220,
      std_dev: 10,
      range: 40,
      percentage_voiced: 1,
    },
    formants: {},
    harmonicity: { mean_hnr_db: null },
    spectral_tilt: null,
  },
  timeline: {
    duration: 1,
    pitch_contour: [[0, null]],
    formant_tracks: [],
    intensity_contour: [],
    waveform_samples: [],
    waveform_sample_rate: 4000,
  },
  metrics: [],
});
export async function setup(locks: LockManager | null = memoryLocks()) {
  const files = new Map<string, Blob>();
  const blobs: BlobRepository = {
    async put(id, blob) {
      files.set(id, blob);
    },
    async get(id) {
      return files.get(id) ?? Promise.reject(new DOMException('Missing', 'NotFoundError'));
    },
    async remove(id) {
      files.delete(id);
    },
    async keys() {
      return [...files.keys()];
    },
  };
  let now = 1000;
  const options = { indexedDB: new IDBFactory(), blobs, channel: null, locks, now: () => now };
  const store = await openBrowserStore(options);
  const context: BrowserContext = {
    store,
    identity: { id: 'test-runtime', version: '1' },
    runtime: {
      async analyze(task) {
        assert.equal(await task.file.text(), 'source');
        return report;
      },
      async presentReport(value) {
        return value;
      },
      cancel() {},
      dispose() {},
    },
    core: profileCore,
    editTranscript: unexpectedTranscriptEdit,
  };
  return {
    context,
    options,
    files,
    advance: (delta: number) => {
      now += delta;
    },
  };
}
export function terminal(app: Pick<BrowserApplication, 'watchJob'>, id: string): Promise<string> {
  return new Promise((resolve) => {
    const subscription = app.watchJob(id, (event) => {
      if (event.type === 'done' || event.type === 'error') {
        subscription.close();
        resolve(event.type);
      }
    });
  });
}
