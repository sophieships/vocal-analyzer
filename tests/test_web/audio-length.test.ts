import { readFile } from 'node:fs/promises';
import { loadVocalCore } from '../../web/vocal-core/vocal-core';
import { decodeAudio, prepareAudio } from '../../web/app/application/audio-decode';
import assert from 'node:assert/strict';
import test from 'node:test';
import {
  ANALYSIS_MAX_SECONDS,
  audioDurationSeconds,
  firstSeconds,
} from '../../web/app/application/audio-length';
import { recordingFile } from '../../web/app/application/wav';

const loadCore = async () =>
  loadVocalCore(await WebAssembly.compile(await readFile('web/vocal-core/vocal_core_wasm.wasm')));

const RATE = 8000;
const LONGER = ANALYSIS_MAX_SECONDS + 10;

function ramp(samples: number): ArrayBuffer {
  const pcm = new Int16Array(samples);
  for (let i = 0; i < samples; i++) pcm[i] = i % 30000;
  return pcm.buffer;
}
function chunk(id: string, body: Uint8Array, littleEndian: boolean): Uint8Array<ArrayBuffer> {
  const out = new Uint8Array(8 + body.length + (body.length % 2));
  out.set([...id].map((c) => c.charCodeAt(0)));
  new DataView(out.buffer).setUint32(4, body.length, littleEndian);
  out.set(body, 8);
  return out;
}
function concat(...parts: Uint8Array[]): Uint8Array<ArrayBuffer> {
  const out = new Uint8Array(parts.reduce((total, part) => total + part.length, 0));
  parts.reduce((offset, part) => {
    out.set(part, offset);
    return offset + part.length;
  }, 0);
  return out;
}
const text = (value: string) => new Uint8Array([...value].map((c) => c.charCodeAt(0)));

function aiff(samples: ArrayBuffer): File {
  const comm = new Uint8Array(18);
  const view = new DataView(comm.buffer);
  view.setUint16(0, 1);
  view.setUint32(2, samples.byteLength / 2);
  view.setUint16(6, 16);
  // 8000 as an 80-bit extended float: exponent 16383 + 12, mantissa 8000 << 51.
  view.setUint16(8, 16383 + 12);
  view.setUint32(10, 8000 * 2 ** 19);
  const big = new Uint8Array(samples.byteLength);
  const source = new DataView(samples);
  for (let i = 0; i < big.length; i += 2)
    new DataView(big.buffer).setInt16(i, source.getInt16(i, true));
  const body = concat(
    text('AIFF'),
    chunk('COMM', comm, false),
    chunk('SSND', concat(new Uint8Array(8), big), false)
  );
  const head = concat(text('FORM'), new Uint8Array(4));
  new DataView(head.buffer).setUint32(4, body.length);
  return new File([concat(head, body)], 'voice.aiff');
}

// MPEG-1 Layer III, 128 kbit/s, 44.1 kHz, no padding: 417-byte frames of 1152 samples.
const MP3_FRAME = 417;
function mp3(frames: number, { xing = false } = {}): File {
  const frame = (tag?: string) => {
    const bytes = new Uint8Array(MP3_FRAME);
    bytes.set([0xff, 0xfb, 0x90, 0x00]);
    if (tag) bytes.set(text(tag), 36);
    return bytes;
  };
  const id3 = concat(text('ID3'), new Uint8Array([4, 0, 0, 0, 0, 0, 20]), new Uint8Array(20));
  const parts = [
    id3,
    ...(xing ? [frame('Xing')] : []),
    ...Array.from({ length: frames }, () => frame()),
    concat(text('TAG'), new Uint8Array(125)),
  ];
  return new File(parts, 'voice.mp3');
}
const mp3Seconds = (frames: number) => (frames * 1152) / 44100;

test('a WAV file is cut to whole sample frames with its other chunks kept', async () => {
  const samples = ramp(LONGER * RATE);
  const plain = recordingFile([samples], LONGER * RATE, RATE, 'voice.wav');
  assert.equal(await audioDurationSeconds(plain), LONGER);
  // A trailing chunk and a data size that runs past the end of the file.
  const bytes = concat(
    new Uint8Array(await plain.arrayBuffer()),
    chunk('LIST', text('INFOtest'), true)
  );
  new DataView(bytes.buffer).setUint32(40, 0xffffffff, true);
  const file = new File([bytes], 'voice.wav', { type: 'audio/wav' });
  const duration = await audioDurationSeconds(file);
  assert.ok(duration !== null && Math.abs(duration - (LONGER + 8 / RATE)) < 1e-9);

  const cut = await firstSeconds(plain, ANALYSIS_MAX_SECONDS);
  assert.equal(cut.name, plain.name);
  assert.equal(await audioDurationSeconds(cut), ANALYSIS_MAX_SECONDS);
  const kept = new Uint8Array(await cut.arrayBuffer());
  assert.deepEqual(
    kept,
    new Uint8Array(
      await recordingFile(
        [samples.slice(0, ANALYSIS_MAX_SECONDS * RATE * 2)],
        ANALYSIS_MAX_SECONDS * RATE,
        RATE,
        'voice.wav'
      ).arrayBuffer()
    )
  );
});

test('an AIFF file is cut with its frame count and chunk sizes rewritten', async () => {
  const samples = ramp(LONGER * RATE);
  const file = aiff(samples);
  assert.equal(await audioDurationSeconds(file), LONGER);
  const cut = await firstSeconds(file, ANALYSIS_MAX_SECONDS);
  assert.equal(await audioDurationSeconds(cut), ANALYSIS_MAX_SECONDS);
  assert.deepEqual(
    new Uint8Array(await cut.arrayBuffer()),
    new Uint8Array(await aiff(samples.slice(0, ANALYSIS_MAX_SECONDS * RATE * 2)).arrayBuffer())
  );
});

test('an MP3 file is cut at a frame boundary, and a VBR header that would claim the old length is dropped', async () => {
  const frames = Math.ceil((LONGER * 44100) / 1152);
  const file = mp3(frames, { xing: true });
  assert.equal(await audioDurationSeconds(file), mp3Seconds(frames));
  const cut = await firstSeconds(file, ANALYSIS_MAX_SECONDS);
  const keptFrames = Math.floor((ANALYSIS_MAX_SECONDS * 44100) / 1152);
  assert.equal(await audioDurationSeconds(cut), mp3Seconds(keptFrames));
  assert.equal(cut.size, 30 + keptFrames * MP3_FRAME);
  assert.ok(!(await cut.text()).includes('Xing'));
});

test('a file whose format is not read has no duration', async () => {
  assert.equal(await audioDurationSeconds(new File(['source'], 'voice.wav')), null);
  assert.equal(await audioDurationSeconds(new File([new Uint8Array(0)], 'empty.mp3')), null);
  await assert.rejects(firstSeconds(new File(['source'], 'voice.mp3'), 1), {
    code: 'INVALID_AUDIO',
  });
});

test('worker PCM decoding preserves the sample rate, AIFF byte order and stereo mean', async () => {
  const input = aiff(Int16Array.of(-32768, 16384, 0).buffer);
  const mono = await decodeAudio(input, input.name, input.size, loadCore);
  assert.equal(mono.sampleRate, 8000);
  assert.deepEqual([...mono.samples], [-1, 0.5, 0]);
  const original = await recordingFile(
    [Int16Array.of(-32768, 16384, 8192, 0).buffer],
    4,
    44100,
    'stereo.wav'
  ).arrayBuffer();
  const header = new DataView(original);
  header.setUint16(22, 2, true);
  header.setUint16(32, 4, true);
  const stereo = new File([original], 'stereo.wav');
  const decoded = await decodeAudio(stereo, stereo.name, stereo.size, loadCore);
  assert.equal(decoded.sampleRate, 44100);
  assert.deepEqual([...decoded.samples], [-0.25, 0.125]);
});

test('worker reads long WAV files in slices and checks float samples before analysis', async () => {
  const frames = 8000 * 60 * 30;
  const bytes = new Int16Array(frames);
  bytes[frames - 1] = -16384;
  const file = recordingFile([bytes.buffer], frames, 8000, 'long.wav');
  file.arrayBuffer = async () => assert.fail('full read');
  const { samples } = await decodeAudio(file, file.name, file.size, loadCore);
  assert.equal(samples.length, frames);
  assert.equal(samples.at(-1), -0.5);
  const malformed = await recordingFile(
    [Float32Array.of(NaN).buffer],
    2,
    16000,
    'bad.wav'
  ).arrayBuffer();
  const header = new DataView(malformed);
  header.setUint16(20, 3, true);
  header.setUint16(32, 4, true);
  header.setUint16(34, 32, true);
  await assert.rejects(
    decodeAudio(new Blob([malformed]), 'bad.wav', malformed.byteLength, loadCore),
    {
      code: 'INVALID_AUDIO',
      message: /non-finite/,
    }
  );
  await assert.rejects(decodeAudio(new Blob(['bad']), 'bad.wav', 3, loadCore), {
    code: 'INVALID_AUDIO',
    message: /Failed to load 'bad.wav'/,
  });
  await assert.rejects(prepareAudio(new File(['bad'], 'song.xyz')), {
    code: 'INVALID_AUDIO',
    message: /Unsupported format/,
  });
});

test('MP3 uses the same MPEG frame boundaries even under a WAV name', async () => {
  for (const [filename, rate, count] of [
    ['mono', 16000, 54095],
    ['stereo-44100', 44100, 149135],
  ] as const) {
    const bytes = await readFile(`spikes/fixtures/cmu-slt-a0001-${filename}.mp3`);
    const file = new File([bytes], 'misnamed.wav');
    const mono = await decodeAudio(await prepareAudio(file), file.name, file.size, loadCore);
    assert.equal(mono.sampleRate, rate);
    assert.equal(mono.samples.length, count);
    assert.ok(mono.samples.some((sample) => sample > 0.1));
  }
});

test('missing extensions are reported without inventing a suffix', async () => {
  await assert.rejects(prepareAudio(new File(['bad'], 'noext')), /has no extension/);
});

test('native decoding preserves FLAC rates and allows for HE-AAC extension rates', async () => {
  const channel = Float32Array.of(0.5, -0.25);
  class Decoder {
    constructor(
      _channels: number,
      _length: number,
      readonly sampleRate: number
    ) {}
    async decodeAudioData() {
      return { numberOfChannels: 1, sampleRate: this.sampleRate, getChannelData: () => channel };
    }
  }
  Object.defineProperty(globalThis, 'OfflineAudioContext', { configurable: true, value: Decoder });
  try {
    const flac = new Uint8Array(42);
    flac.set(text('fLaC'));
    flac[7] = 34;
    new DataView(flac.buffer).setUint32(18, 22050 << 12);
    const m4a = (rate: number) => {
      const bytes = new Uint8Array(48);
      bytes.set(text('ftyp'), 4);
      bytes.set(text('mp4a'), 16);
      const header = new DataView(bytes.buffer);
      header.setUint32(12, 36);
      header.setUint16(44, rate);
      return new File([bytes], 'memo.m4a');
    };
    for (const [file, rate] of [
      [m4a(8000), 48000],
      [m4a(22050), 48000],
      [m4a(44100), 44100],
      [new File([flac], 'take.wav'), 22050],
      [new File([Uint8Array.of(0x1a, 0x45, 0xdf, 0xa3)], 'take.webm'), 48000],
    ] as const) {
      const audio = await prepareAudio(file);
      assert.ok(!(audio instanceof Blob));
      assert.equal(audio.sampleRate, rate);
      assert.equal(audio.samples, channel);
    }
  } finally {
    Reflect.deleteProperty(globalThis, 'OfflineAudioContext');
  }
});

test('G.711 WAV expands A-law and mu-law to Praat amplitudes', async () => {
  for (const [tag, expected] of [
    [6, [-5504, -848, 5504, 848]],
    [7, [-32124, 0, 32124, 0]],
  ] as const) {
    const bytes = await recordingFile(
      [Uint8Array.of(0, 127, 128, 255).buffer],
      2,
      8000,
      'voice.wav'
    ).arrayBuffer();
    const view = new DataView(bytes);
    view.setUint16(20, tag, true);
    view.setUint32(28, 8000, true);
    view.setUint16(32, 1, true);
    view.setUint16(34, 8, true);
    const file = new File([bytes], 'voice.wav');
    const { samples } = await decodeAudio(file, file.name, file.size, loadCore);
    assert.deepEqual(
      Array.from(samples, (x) => x * 32768),
      expected
    );
  }
});

test('12-bit WAV and 20-bit AIFF use left-aligned whole-byte containers', async () => {
  const wav = await recordingFile(
    [Int16Array.of(-32768, 16384).buffer],
    2,
    16000,
    'voice.wav'
  ).arrayBuffer();
  new DataView(wav).setUint16(34, 12, true);
  const iff = await aiff(new ArrayBuffer(6)).arrayBuffer();
  const view = new DataView(iff);
  view.setUint32(22, 2);
  view.setUint16(26, 20);
  new Uint8Array(iff, 54).set([0x80, 0, 0, 0x40, 0, 0]);
  for (const file of [new File([wav], 'voice.aiff'), new File([iff], 'voice.wav')]) {
    const { samples } = await decodeAudio(await prepareAudio(file), file.name, file.size, loadCore);
    assert.deepEqual([...samples], [-1, 0.5]);
  }
});

test('a damaged MP3 that traps WASM reports INVALID_AUDIO and discards the trapped core', async () => {
  const damaged = Buffer.from(
    '/+MoxA8gU67MyY9oAFZ+QYv3ALuKShMVUnj+Gwq7cwBsBDksgWDUJFOdACGOwM0zEnADYIpqyeeRicZMP50nqWNR' +
      '/K0y70Eqi4PJLJ/OMRl57nM2dNMu1Iov6uPht9I9pjyVUrat/8/2/3S79Xv/WX3fW3/nVa0um3RbMes0WirIgghP' +
      '5NuAAbSx0R/pAhAB/+MoxBAdEgrSX7soAIyUPR9aS7ZHWle7/a1xKYP5V3/LWtHYQiLzGf6B8eSb8oTAOOUVMZ1y' +
      'CYOJh6Y1c7xMeRfVTjyh91/OgfOQcSanD5yuD4OJ4g+CAIBhnKFx3xcBJ7gmY/qULFwwGxCs+J3hCzuqEFLhA0Ab' +
      '/VOCMACwQ2+s4mFTDuPJGj9aBPwqi5Oc/w==',
    'base64'
  );
  let discarded = 0;
  const freshCore = async () => loadCore();
  await assert.rejects(
    decodeAudio(new Blob([damaged]), 'damaged.mp3', damaged.byteLength, freshCore, () => {
      discarded += 1;
    }),
    { code: 'INVALID_AUDIO', message: /Failed to load 'damaged\.mp3'/ }
  );
  assert.equal(discarded, 1);
  const valid = await readFile('spikes/fixtures/cmu-slt-a0001-mono.mp3');
  const mono = await decodeAudio(new Blob([valid]), 'mono.mp3', valid.byteLength, freshCore);
  assert.equal(mono.sampleRate, 16000);
  assert.equal(mono.samples.length, 54095);
  assert.ok(mono.decoderHeap && mono.decoderHeap >= mono.samples.byteLength);
});
