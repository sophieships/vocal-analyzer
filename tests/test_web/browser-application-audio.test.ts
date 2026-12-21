// The browser application and a recording's audio: the analysis length cap, and decoding a
// compressed upload to the mono WAV that is stored and analyzed.
import assert from 'node:assert/strict';
import { resolveObjectURL } from 'node:buffer';
import test from 'node:test';
import { report, setup, terminal } from './browser-application-fixture';
import { createBrowserApplication } from '../../web/app/application/browser';
import type { ApplicationError } from '../../web/app/application/contracts';
import { recordingFile } from '../../web/app/application/wav';
import {
  ANALYSIS_MAX_SECONDS,
  analyzableFile,
  audioDurationSeconds,
  startAnalysisWithinCap,
} from '../../web/app/application/audio-length';

test('a recording longer than the analysis cap is reported and refused before it is stored, or its beginning analyzed when the person agrees', async () => {
  const { context } = await setup();
  const analyzed: number[] = [];
  context.runtime.analyze = async (task) => {
    analyzed.push((await audioDurationSeconds(task.file))!);
    return report;
  };
  const app = createBrowserApplication(context);
  const rate = 8000;
  const long = recordingFile(
    [new Int16Array((ANALYSIS_MAX_SECONDS + 30) * rate).buffer],
    (ANALYSIS_MAX_SECONDS + 30) * rate,
    rate,
    'long.wav'
  );
  assert.equal((await app.getCapabilities()).analysisMaxSeconds, 1800);

  await assert.rejects(
    app.startAnalysis(long, {}),
    (error: ApplicationError) =>
      error.code === 'AUDIO_TOO_LONG' && /30 min 30 s long.*up to 30 minutes/.test(error.message)
  );
  await assert.rejects(app.finalizeRecording(long, {}, 'hold'), { code: 'AUDIO_TOO_LONG' });
  const questions: string[] = [];
  assert.equal(
    await startAnalysisWithinCap(app, long, {}, async (message) => {
      questions.push(message);
      return false;
    }),
    null
  );
  assert.deepEqual(await context.store.listJobs(), []);
  assert.match(questions[0], /Analyze the first 30 minutes\?/);

  const accepted = await startAnalysisWithinCap(app, long, {}, async () => true);
  assert.equal(await terminal(app, accepted!.job_id), 'done');
  assert.deepEqual(analyzed, [1800]);
  assert.equal(
    await audioDurationSeconds(await context.store.sessionAudio(accepted!.job_id)),
    1800
  );

  // A take that reaches the cap exactly is kept whole.
  const take = recordingFile(
    [new Int16Array(ANALYSIS_MAX_SECONDS * rate).buffer],
    ANALYSIS_MAX_SECONDS * rate,
    rate,
    'take.wav'
  );
  const held = await app.finalizeRecording(take, {}, 'hold');
  assert.equal((await app.getJob(held.job_id)).status, 'held');
  app.dispose();
  context.store.close();
});

function flac(frames: number, rate = 8000) {
  const info = new DataView(new ArrayBuffer(42));
  info.setUint32(0, 0x664c6143);
  info.setUint32(4, 0x80000022);
  info.setBigUint64(18, (BigInt(rate) << 44n) | (15n << 36n) | BigInt(frames));
  return new File([info.buffer], 'voice.flac');
}

class FakeOfflineAudioContext {
  constructor(
    readonly channels: number,
    readonly length: number,
    readonly sampleRate: number
  ) {}
  async decodeAudioData(bytes: ArrayBuffer) {
    const text = new TextDecoder().decode(bytes);
    const channels =
      text === '....ftypstereo'
        ? [
            Float32Array.of(1, 0.5, -0.25, 1, -1.5, -0.5, 1).subarray(1, 6),
            Float32Array.of(0.25, 0.25, 0, -1, -0.5),
          ]
        : [
            new Float32Array(
              (text.startsWith('fLaC') && new DataView(bytes).getUint32(22)) || 3 * this.sampleRate
            ),
          ];
    return {
      length: channels[0].length,
      numberOfChannels: channels.length,
      sampleRate: this.sampleRate,
      getChannelData: (channel: number) => channels[channel],
    };
  }
}

test('an M4A or FLAC upload is decoded to a mono WAV before it is stored and analyzed', async () => {
  const { context } = await setup();
  const analyzed: string[] = [];
  context.runtime.analyze = async (task) => {
    analyzed.push(task.file.name);
    return report;
  };
  Object.defineProperty(globalThis, 'OfflineAudioContext', {
    configurable: true,
    value: FakeOfflineAudioContext,
  });
  try {
    const app = createBrowserApplication(context);
    const accepted = await app.startAnalysis(
      new File(['....ftypstereo'], 'Memo 1.M4A', { type: 'audio/mp4' }),
      {}
    );
    assert.equal(await terminal(app, accepted.job_id), 'done');
    assert.deepEqual(analyzed, ['Memo 1.wav']);
    assert.equal((await app.listSessions()).items[0].filename, 'Memo 1.wav');
    const stored = await context.store.sessionAudio(accepted.job_id);
    const header = new DataView(await stored.slice(0, 44).arrayBuffer());
    assert.equal(new TextDecoder().decode(await stored.slice(0, 4).arrayBuffer()), 'RIFF');
    assert.equal(header.getUint16(22, true), 1);
    assert.equal(header.getUint32(24, true), 48000);
    // The two channels averaged, then scaled by 32767 and rounded half to even.
    assert.deepEqual(
      [...new Int16Array(await stored.slice(44).arrayBuffer())],
      [12288, 0, 16384, -32767, -16384]
    );

    await assert.rejects(
      app.startAnalysis(new File(['not audio'], 'memo.flac'), {}),
      (error: ApplicationError) =>
        error.code === 'INVALID_AUDIO' && /could not read the \.flac file/.test(error.message)
    );
    assert.equal((await context.store.listJobs()).length, 1);

    const cut = await startAnalysisWithinCap(app, flac(1830 * 8000), {}, async () => true);
    assert.equal(await terminal(app, cut!.job_id), 'done');
    assert.equal(await audioDurationSeconds(await context.store.sessionAudio(cut!.job_id)), 1800);
    app.dispose();
    context.store.close();
  } finally {
    Reflect.deleteProperty(globalThis, 'OfflineAudioContext');
  }
});

test('declining an over-limit FLAC reads only its header, including the high bits of the sample count', async () => {
  const { context } = await setup();
  const app = createBrowserApplication(context);
  try {
    for (const [file, max] of [
      [flac(1800.5 * 8000), 1800],
      [flac(2 ** 32 + 8000), 1800],
      [flac(33554422, 48000), 699],
    ] as const) {
      file.arrayBuffer = async () => assert.fail('full read before consent');
      const result = await startAnalysisWithinCap(app, file, {}, async (_message, seconds) => {
        assert.equal(seconds, max);
        return false;
      });
      assert.equal(result, null);
    }
    assert.deepEqual(await context.store.listJobs(), []);
  } finally {
    app.dispose();
    context.store.close();
  }
});

test('M4A and WebM ask before decoding only when the audio clearly exceeds the limit', async () => {
  let duration = 3;
  let videoWidth = 0;
  let source = '';
  class Media {
    duration = duration;
    videoWidth = videoWidth;
    onloadedmetadata!: () => void;
    set src(url: string) {
      source = url;
      this.onloadedmetadata();
    }
    removeAttribute() {}
    load() {}
  }
  Object.assign(globalThis, {
    document: { createElement: () => new Media() },
    OfflineAudioContext: FakeOfflineAudioContext,
  });
  try {
    const m4a = new File(['....ftypmemo'], 'memo.m4a');
    const webm = new File([Uint8Array.of(0x1a, 0x45, 0xdf, 0xa3)], 'memo.webm');
    for (const file of [m4a, webm]) {
      let reads = 0;
      file.arrayBuffer = async () => {
        reads++;
        return file.slice().arrayBuffer();
      };
      await assert.rejects(analyzableFile(file, 96044), { code: 'AUDIO_TOO_LONG' });
      assert.equal(reads, 0);
      assert.ok(source);
      assert.equal(resolveObjectURL(source), undefined);
      const result = await startAnalysisWithinCap(
        {
          async startAnalysis(input) {
            const kept = await analyzableFile(input, 96044);
            assert.equal(await audioDurationSeconds(kept), 1);
            return { job_id: 'trimmed' };
          },
        },
        file,
        {},
        async () => true
      );
      assert.equal(result?.job_id, 'trimmed');
      assert.equal(reads, 1);
    }
    duration = 3.05;
    assert.equal((await analyzableFile(m4a, 288044)).size, 288044);
    duration = Infinity;
    assert.equal((await analyzableFile(webm, 288044)).size, 288044);
    duration = 0.2;
    await assert.rejects(analyzableFile(webm, 96044), { code: 'AUDIO_TOO_LONG' });
    duration = 60;
    videoWidth = 640;
    assert.equal((await analyzableFile(webm, 288044)).size, 288044);
  } finally {
    Reflect.deleteProperty(globalThis, 'document');
    Reflect.deleteProperty(globalThis, 'OfflineAudioContext');
  }
});

test('the browser keeps exactly the allowed WAV frames after a single decode', async () => {
  Object.defineProperty(globalThis, 'OfflineAudioContext', {
    configurable: true,
    value: FakeOfflineAudioContext,
  });
  try {
    assert.equal((await analyzableFile(flac(8000), 32044)).size, 32044);
    for (const [file, bytes] of [
      [flac(8001), 32044],
      [flac(0), 32044],
      [new File(['....ftypmemo'], 'memo.m4a'), 96044],
      [new File([Uint8Array.of(0x1a, 0x45, 0xdf, 0xa3)], 'memo.webm'), 96044],
    ] as const) {
      let reads = 0;
      file.arrayBuffer = async () => {
        reads++;
        return file.slice().arrayBuffer();
      };
      const result = await startAnalysisWithinCap(
        {
          async startAnalysis(input, _settings, original) {
            const kept = await analyzableFile(input, bytes);
            assert.equal(original, file);
            assert.equal(kept.size, bytes);
            assert.equal(await audioDurationSeconds(kept), 1);
            return { job_id: 'trimmed' };
          },
        },
        file,
        {},
        async (_message, seconds) => {
          assert.equal(seconds, 1);
          return true;
        }
      );
      assert.equal(result?.job_id, 'trimmed');
      assert.equal(reads, 1);
    }
  } finally {
    Reflect.deleteProperty(globalThis, 'OfflineAudioContext');
  }
});

test('the browser lists capture conditions without exposing the report path', async () => {
  const { context } = await setup();
  const analysis = structuredClone(report.analysis);
  analysis.audio_info.setup_fingerprint = 'a'.repeat(32);
  analysis.audio_info.effective_bandwidth_hz = 3400;
  context.runtime.analyze = async () => ({ ...report, analysis });
  const app = createBrowserApplication(context);
  const { job_id } = await app.startAnalysis(new File(['source'], 'voice.wav'), {});
  assert.equal(await terminal(app, job_id), 'done');
  const info = (await app.listSessions()).items[0].audio_info!;
  assert.equal(info.sample_rate, 16000);
  assert.equal(info.setup_fingerprint, 'a'.repeat(32));
  assert.equal(info.effective_bandwidth_hz, 3400);
  assert.ok(!('file_path' in info));
  app.dispose();
  context.store.close();
});

test('an import within the duration limit cannot make the library unexportable', async () => {
  const { context } = await setup();
  const app = createBrowserApplication(context);
  const header = recordingFile([], 64 * 2 ** 20, 48000, 'large.wav');
  const block = new Blob([new Uint8Array(2 ** 20)]);
  const file = new File([header, ...Array(128).fill(block)], header.name);
  await assert.rejects(app.startAnalysis(file, {}), { code: 'AUDIO_TOO_LONG' });
  assert.deepEqual(await context.store.listJobs(), []);
  app.dispose();
  context.store.close();
});

for (const minutes of [25, 40]) {
  test(`a ${minutes}-minute mono 48 kHz WAV trims to a backup-safe duration`, async () => {
    const { ARCHIVE_LIMITS } = await import('../../web/app/storage/archive-format');
    const frames = minutes * 60 * 48000;
    const file = recordingFile([new ArrayBuffer(frames * 2)], frames, 48000, 'speech.wav');
    const result = await startAnalysisWithinCap(
      {
        async startAnalysis(input, _settings, original) {
          await analyzableFile(input, ARCHIVE_LIMITS.artifactBytes);
          assert.equal(original, file);
          assert.ok(input.size <= ARCHIVE_LIMITS.artifactBytes);
          assert.equal(await audioDurationSeconds(input), 1398);
          return { job_id: 'trimmed' };
        },
      },
      file,
      {},
      async (message, max) => {
        assert.equal(max, 1398);
        assert.match(message, /Analyze the first 23 min 18 s/);
        return true;
      }
    );
    assert.equal(result?.job_id, 'trimmed');
  });
}
