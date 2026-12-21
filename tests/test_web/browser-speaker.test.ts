import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { runInNewContext } from 'node:vm';
import { build } from 'esbuild';
import { ApplicationError } from '../../web/app/application/contracts';
import { BrowserSpeakerHistory } from '../../web/app/inference/speaker-history';
import { BrowserSpeakerInference, type SpeakerDependencies } from '../../web/app/inference/speaker';
import {
  asPipelineEmbedding,
  compatibleSpeakerEmbedding,
  normalizeSpeakerEmbedding,
} from '../../web/app/inference/speaker-identity';
import { parseModelManifest, verifyAsset } from '../../web/app/packages/manifest';
import { embedding, FakeWorker, manifest, withWorkerGlobal } from './speaker-fixture';

function setup(stall = false) {
  const order: string[] = [];
  const acoustic = new FakeWorker((worker, message) => {
    assert.equal((message as { kind: string }).kind, 'speaker-features');
    worker.reply({ kind: 'speaker-features', frames: 1, features: new Float32Array(80) });
  });
  const onnx = new FakeWorker((worker) => {
    if (!stall) worker.reply({ type: 'complete', embedding });
  });
  const runtime: SpeakerDependencies['runtime'] = {
    async reserveLive() {
      order.push('reserve');
      return {
        worker: acoustic,
        release() {
          order.push('release-runtime');
        },
      };
    },
  };
  const packages: SpeakerDependencies['packages'] = {
    async status() {
      return { manifest };
    },
    async acquire() {
      return {
        manifest,
        async readAsset() {
          assert.equal(acoustic.terminated, true);
          order.push('asset');
          return new Uint8Array([1]);
        },
        release() {
          order.push('release-package');
        },
      };
    },
    async remove() {
      assert.ok(order.includes('release-package'));
      order.push('removed');
    },
  };
  const inference = new BrowserSpeakerInference({
    runtime,
    packages,
    createWorker() {
      order.push('onnx');
      return onnx;
    },
  });
  return { inference, order, acoustic, onnx, runtime, packages };
}

test('artifact and preprocessing identities gate the shared inference boundary', () => {
  assert.equal(compatibleSpeakerEmbedding(embedding), true);
  assert.deepEqual(asPipelineEmbedding(embedding).slice(1), ['wespeaker_voxceleb_resnet34', 'LM']);
  for (const changed of [
    { ...embedding, artifact_sha256: 'a'.repeat(64) },
    { ...embedding, preprocessing_id: 'b'.repeat(64) },
    {
      embedding: embedding.embedding,
      model_name: embedding.model_name,
      model_version: embedding.model_version,
    },
    { ...embedding, embedding: [NaN] },
  ])
    assert.throws(() => asPipelineEmbedding(changed), /incompatible/);
});

test('the browser accepts the ONNX Runtime shipped by the speaker package builder', async () => {
  const directory = await mkdtemp(join(tmpdir(), 'speaker-package-'));
  try {
    const model = join(directory, 'voxceleb_resnet34_LM.onnx');
    const output = join(directory, 'package');
    await writeFile(model, 'fixture model');
    execFileSync(
      'python3',
      [
        '-c',
        `import runpy, sys
from unittest.mock import patch
sys.argv = sys.argv[1:]
with patch("vocal_analyzer.engine.neural.manifest.verify_sha256"):
    runpy.run_path(sys.argv[0], run_name="__main__")`,
        'web/app/inference/speaker-package.py',
        model,
        output,
      ],
      { env: { ...process.env, PYTHONPATH: 'src' } }
    );
    const built = parseModelManifest(
      JSON.parse(await readFile(join(output, 'manifest.json'), 'utf8'))
    );
    // The model download is outside this test. Substitute its pinned hash for the stand-in's.
    built.assets.find((asset) => asset.path === 'voxceleb_resnet34_LM.onnx')!.sha256 =
      '7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068';
    for (const path of ['ort-wasm-simd-threaded.wasm', 'ort-wasm-simd-threaded.mjs']) {
      const asset = built.assets.find((asset) => asset.path === path);
      assert.ok(asset, `Missing shipped runtime asset: ${path}`);
      await verifyAsset(await readFile(join(output, path)), asset);
    }
    const { inference, packages } = setup();
    packages.status = async (id) =>
      id === `${built.package_id}@${built.version}` ? { manifest: built } : null;
    await withWorkerGlobal(async () => {
      assert.deepEqual(await inference.capability(), { state: 'available' });
    });
    assert.equal(built.versions['onnxruntime-web'], '1.31.1');
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});

test('inference frees acoustic heap before model allocation and releases both leases', async () => {
  const { inference, order, onnx } = setup();
  assert.deepEqual(await inference.infer(new File(['audio'], 'test.wav')), embedding);
  assert.equal(onnx.terminated, true);
  assert.deepEqual(order, [
    'reserve',
    'asset',
    'asset',
    'asset',
    'onnx',
    'release-runtime',
    'release-package',
  ]);
});

test('a failed speaker session release revokes the module URL and replies once with failure', async () => {
  const bundle = await build({
    entryPoints: ['web/app/inference/speaker.worker.ts'],
    bundle: true,
    write: false,
    format: 'iife',
    external: ['onnxruntime-web/wasm'],
  });
  const ort = {
    env: { wasm: {} },
    Tensor: class {},
    InferenceSession: {
      async create() {
        return {
          inputNames: ['input'],
          outputNames: ['output'],
          async run() {
            return {
              output: { type: 'float32', dims: [1, 256], data: new Float32Array(256).fill(1) },
            };
          },
          async release() {
            throw new Error('Could not release the speaker session.');
          },
        };
      },
    },
  };
  const replies: unknown[] = [];
  const revoked: string[] = [];
  const scope = {
    onmessage: (_event: { data: unknown }) => {},
    postMessage: (message: unknown) => {
      replies.push(structuredClone(message));
    },
  };
  runInNewContext(bundle.outputFiles[0].text, {
    self: scope,
    Blob,
    Error,
    require: () => ort,
    URL: {
      createObjectURL: () => 'blob:test/speaker-module',
      revokeObjectURL: (url: string) => revoked.push(url),
    },
  });
  scope.onmessage({
    data: {
      model: new Uint8Array([1]),
      wasm: new Uint8Array([2]),
      module: new Uint8Array([3]),
      frames: 1,
      features: new Float32Array(80),
    },
  });
  await new Promise<void>((resolve) => setImmediate(resolve));

  assert.deepEqual(replies, [
    { type: 'failed', message: 'Could not release the speaker session.' },
  ]);
  assert.deepEqual(revoked, ['blob:test/speaker-module']);
});

test('removing an active model cancels inference before releasing package storage', async () => {
  const { inference, order, onnx } = setup(true);
  const pending = inference.infer(new File(['audio'], 'test.wav'));
  const rejected = assert.rejects(
    pending,
    (error) => error instanceof DOMException && error.name === 'AbortError'
  );
  // Let the asynchronous lease and asset reads reach the inference worker.
  while (!order.includes('onnx')) await new Promise((resolve) => setImmediate(resolve));
  await inference.remove();
  await rejected;
  assert.equal(onnx.terminated, true);
  assert.equal(order.at(-1), 'removed');
});

test('reference and session cohorts survive reload while imported legacy records are excluded', async () => {
  const data = new Map<string, unknown>();
  const store = {
    async getSetting<T>(key: string) {
      return data.get(key) as T | undefined;
    },
    async updateSetting<T>(key: string, updater: (value: T | undefined) => T) {
      data.set(key, structuredClone(updater(data.get(key) as T | undefined)));
    },
  };
  const { inference } = setup();
  const methods = {
    async infer() {
      return embedding;
    },
  } satisfies Pick<BrowserSpeakerInference, 'infer'>;
  Object.assign(inference, methods);
  const first = new BrowserSpeakerHistory(store, inference);
  await first.enroll(new File(['fixture'], 'test.wav'), 'Target');
  await first.saveSession({
    session_id: 'new',
    label: 'new',
    timestamp: '2026-09-22',
    speaker: embedding,
  });
  const exported = structuredClone([...data]);
  data.clear();
  for (const [key, value] of exported) data.set(key, value);
  (data.get('speaker-embeddings') as unknown[]).push({
    session_id: 'old',
    timestamp: '2026-09-21',
    speaker: { ...embedding, artifact_sha256: 'a'.repeat(64) },
  });
  const reloaded = new BrowserSpeakerHistory(store, inference);
  assert.deepEqual(await reloaded.reference('target'), embedding);
  const trajectory = await reloaded.trajectory(['old', 'new', 'missing']);
  assert.equal(trajectory.unavailable_session_count, 2);
  assert.equal(trajectory.reference?.id, 'new');
  assert.equal(trajectory.points.length, 1);
  assert.equal(trajectory.points[0].similarity, 1);
  const vector = Array(256).fill(0);
  vector[0] = 1;
  vector[1] = 1;
  await reloaded.saveSession({
    session_id: 'other',
    label: 'other',
    timestamp: '2026-09-23',
    speaker: normalizeSpeakerEmbedding(vector),
  });
  const scores = await reloaded.trajectory(['new', 'other']);
  assert.deepEqual(
    scores.points.map((point) => point.similarity),
    [1, 0.000894]
  );
  await reloaded.deleteSession('new');
  assert.equal((await reloaded.trajectory(['old'])).points.length, 0);
});

test('speaker capabilities distinguish absent, incompatible, failed, available, and unsupported', async () => {
  const original = Object.getOwnPropertyDescriptor(globalThis, 'Worker');
  Object.defineProperty(globalThis, 'Worker', { configurable: true, value: FakeWorker });
  let installed: { manifest: typeof manifest } | null = { manifest };
  let failed = false;
  const inference = new BrowserSpeakerInference({
    runtime: {
      reserveLive: async () => {
        throw new Error('Capability probe must not create workers');
      },
    },
    packages: {
      async status() {
        if (failed) throw new Error('Storage unavailable');
        return installed;
      },
      async acquire() {
        throw new Error('Capability probe must not acquire model bytes');
      },
      async remove() {},
    },
  });
  try {
    assert.equal((await inference.capability()).state, 'available');
    installed = null;
    assert.equal((await inference.capability()).state, 'uninstalled');
    installed = { manifest: { ...manifest, version: 'different-weights' } };
    assert.equal((await inference.capability()).state, 'incompatible');
    failed = true;
    assert.equal((await inference.capability()).state, 'failed');
    Reflect.deleteProperty(globalThis, 'Worker');
    assert.equal((await inference.capability()).state, 'unsupported');
  } finally {
    if (original) Object.defineProperty(globalThis, 'Worker', original);
    else Reflect.deleteProperty(globalThis, 'Worker');
  }
});

test('cancellation during the scheduler reservation surfaces AbortError', async () => {
  const controller = new AbortController();
  let released = false;
  const inference = new BrowserSpeakerInference({
    runtime: {
      async reserveLive() {
        controller.abort();
        throw new Error('Analysis canceled.');
      },
    },
    packages: {
      async status() {
        return { manifest };
      },
      async acquire() {
        return {
          manifest,
          readAsset: async () => new Uint8Array(),
          release() {
            released = true;
          },
        };
      },
      async remove() {},
    },
  });
  await assert.rejects(
    inference.infer(new File(['audio'], 'test.wav'), controller.signal),
    (error) => error instanceof DOMException && error.name === 'AbortError'
  );
  assert.equal(released, true);
});

test('embeddings that are not 256-dimensional are rejected where they enter', () => {
  assert.throws(() => normalizeSpeakerEmbedding(Array.from({ length: 255 }, () => 1)), {
    code: 'EMBEDDING_UNUSABLE',
  });
  const short = { ...embedding, embedding: Array.from({ length: 255 }, () => Math.sqrt(1 / 255)) };
  assert.equal(compatibleSpeakerEmbedding(short), false);
  assert.throws(() => asPipelineEmbedding(short), { code: 'EMBEDDING_MODEL_MISMATCH' });
});

test('a failure of one inference leaves the model available for the next', () =>
  withWorkerGlobal(async () => {
    for (const failure of [
      new ApplicationError('JOB_CONFLICT', 'Live capture already owns the worker.'),
      new ApplicationError('SPEAKER_INFERENCE_FAILED', 'Audio is too short.'),
    ]) {
      const { inference, runtime } = setup();
      const reserveLive = runtime.reserveLive;
      runtime.reserveLive = async () => {
        runtime.reserveLive = reserveLive;
        throw failure;
      };
      await assert.rejects(inference.infer(new File(['audio'], 'test.wav')), {
        code: failure.code,
      });
      assert.equal((await inference.capability()).state, 'available');
      assert.deepEqual(await inference.infer(new File(['audio'], 'test.wav')), embedding);
    }
  }));

test('a missing or corrupt installed model marks speaker inference failed', () =>
  withWorkerGlobal(async () => {
    const missing = setup();
    missing.packages.acquire = async (id) => {
      throw new Error(`Package is not installed: ${id}`);
    };
    const corrupt = setup();
    const acquire = corrupt.packages.acquire;
    corrupt.packages.acquire = async (id) => ({
      ...(await acquire(id)),
      readAsset: async (path) => {
        throw new Error(`Package integrity check failed: ${path}`);
      },
    });
    for (const { inference } of [missing, corrupt]) {
      await assert.rejects(inference.infer(new File(['audio'], 'test.wav')));
      assert.equal((await inference.capability()).state, 'failed');
    }
  }));

test('inference without an installed model says to install it and leaves the model installable', () =>
  withWorkerGlobal(async () => {
    const { inference, packages, order } = setup();
    const status = packages.status;
    packages.status = async () => null;
    await assert.rejects(inference.infer(new File(['audio'], 'test.wav')), {
      code: 'MODEL_NOT_INSTALLED',
      message:
        'The speaker similarity model is not installed. Install it in Settings, under Analyzer.',
    });
    assert.deepEqual(order, []);
    assert.equal((await inference.capability()).state, 'uninstalled');
    packages.status = status;
    assert.equal((await inference.capability()).state, 'available');
  }));

test('a cold acoustic worker extracts features from PCM without loading the analyzer', async () => {
  const { runBundledWorker } = await import('./browser-worker-fixture');
  const { recordingFile } = await import('../../web/app/application/wav');
  const replies: { features: Float32Array; frames: number; message: string }[] = [];
  const dispatch = await runBundledWorker({
    Blob,
    TextEncoder,
    TextDecoder,
    Uint8Array,
    URL,
    crypto,
    get testPython() {
      return assert.fail('Unexpected analyzer load');
    },
    self: { postMessage: (event: unknown) => replies.push(event as (typeof replies)[number]) },
  });
  const samples = Int16Array.from({ length: 560 }, (_, i) => (i < 400 ? i * 50 : 0));
  const send = async (pcm: Int16Array<ArrayBuffer>) => {
    const audio = recordingFile([pcm.buffer], pcm.length, 16000, 'speaker.wav');
    dispatch({
      data: {
        kind: 'speaker-features',
        id: 'test',
        audio,
        name: audio.name,
        byteLength: audio.size,
      },
    });
    await new Promise((resolve) => setImmediate(resolve));
    const reply = replies.shift();
    assert.ok(reply);
    return reply;
  };
  const { features, frames } = await send(samples);
  assert.equal(frames, 2);
  assert.equal(features.length, 160);
  assert.ok(features.every(Number.isFinite));
  assert.ok(Math.abs(features[0]) > 0);
  assert.equal(features[0], -features[80]);
  assert.match((await send(samples.slice(0, 399))).message, /too short/);
});
