import assert from 'node:assert/strict';
import test from 'node:test';
import { decodeAudio } from '../../web/app/application/audio-decode';
import { audioDurationSeconds } from '../../web/app/application/audio-length';

const RATE = 8000;
const text = (value: string) => [...value].map((c) => c.charCodeAt(0));
const number = (value: number, width: number, little: boolean) => {
  const bytes = Array.from({ length: width }, (_, i) => Math.floor(value / 2 ** (8 * i)) & 255);
  return little ? bytes : bytes.reverse();
};
// A chunk is its id, its size, its bytes, and one more byte when the size is odd.
const chunk = (id: string, body: number[], little: boolean, size = body.length) => [
  ...text(id),
  ...number(size, 4, little),
  ...body,
  ...(body.length % 2 ? [0] : []),
];
const container = (id: string, kind: string, little: boolean, chunks: number[][]) => {
  const body = [...text(kind), ...chunks.flat()];
  return new File([new Uint8Array([...text(id), ...number(body.length, 4, little), ...body])], id);
};

function format(tag: number, bits: number, channels = 1, subtype?: number) {
  const frame = (channels * bits) / 8;
  const extension = subtype === undefined ? [] : [...number(22, 2, true), ...number(bits, 2, true)];
  // The extension: its size, valid bits, speaker mask, then a 16-byte id starting with the real tag.
  if (subtype !== undefined)
    extension.push(...number(0, 4, true), ...number(subtype, 2, true), ...new Array(14).fill(0));
  return [
    ...number(tag, 2, true),
    ...number(channels, 2, true),
    ...number(RATE, 4, true),
    ...number(RATE * frame, 4, true),
    ...number(frame, 2, true),
    ...number(bits, 2, true),
    ...extension,
  ];
}
const wav = (fmt: number[], data: number[], before: number[][] = []) =>
  container('RIFF', 'WAVE', true, [chunk('fmt ', fmt, true), ...before, chunk('data', data, true)]);
const floats = (...values: number[]) => [...new Uint8Array(Float32Array.from(values).buffer)];

function aiff(frames: number, sound: number[]) {
  // 8000 as an 80-bit extended float is 1.953125 * 2^12: exponent 16383 + 12 = 0x400b and
  // mantissa 1.953125 * 2^63 = 0xfa00000000000000.
  const rate = [0x40, 0x0b, 0xfa, 0, 0, 0, 0, 0, 0, 0];
  const comm = [0, 1, ...number(frames, 4, false), 0, 16, ...rate];
  return container('FORM', 'AIFF', false, [
    chunk('COMM', comm, false),
    chunk('SSND', sound, false),
  ]);
}

const samples = async (file: File) =>
  Array.from(
    (await decodeAudio(file, file.name, file.size, () => assert.fail('no MP3 decoder is needed')))
      .samples
  );

test('8-bit WAV is centered on 128', async () => {
  // (128 - 128) / 128 = 0, (192 - 128) / 128 = 0.5, (0 - 128) / 128 = -1.
  assert.deepEqual(await samples(wav(format(1, 8), [128, 192, 0, 128])), [0, 0.5, -1, 0]);
});

test('24-bit stereo WAV is mixed to the mean of its channels', async () => {
  // 0x400000 / 2^23 = 0.5 and 0xe00000 is -0x200000 / 2^23 = -0.25. Their mean is 0.125.
  const file = wav(format(1, 24, 2), [0, 0, 0x40, 0, 0, 0xe0]);
  assert.deepEqual(await samples(file), [0.125]);
  assert.equal(await audioDurationSeconds(file), 1 / RATE);
});

test('float WAV is read as float, also when the extended header names the format', async () => {
  for (const fmt of [format(3, 32), format(0xfffe, 32, 1, 3)])
    assert.deepEqual(await samples(wav(fmt, floats(0.5, -0.25))), [0.5, -0.25]);
});

test('an odd-sized chunk before the audio is skipped with its padding byte', async () => {
  const note = chunk('LIST', text('INFOa'), true);
  const file = wav(format(1, 16), [0, 0x40, 0, 0x80], [note]);
  assert.deepEqual(await samples(file), [0.5, -1]);
});

test('compressed WAV has no PCM length and is refused', async () => {
  const file = wav(format(2, 16), [0, 0x40, 0, 0x80]);
  assert.equal(await audioDurationSeconds(file), null);
  await assert.rejects(samples(file), { code: 'INVALID_AUDIO' });
});

test('AIFF audio starts after the offset its sound chunk declares', async () => {
  // Offset 4, block size 0, four bytes to skip, then 0x4000 = 0.5 and 0x8000 = -1.
  const sound = [0, 0, 0, 4, 0, 0, 0, 0, 0x7f, 0xff, 0x7f, 0xff, 0x40, 0, 0x80, 0];
  assert.deepEqual(await samples(aiff(2, sound)), [0.5, -1]);
});

test('AIFF length is the smaller of the declared frames and the frames present', async () => {
  const sound = [0, 0, 0, 0, 0, 0, 0, 0, 0x40, 0, 0x80, 0, 0x20, 0];
  for (const [declared, expected] of [
    [100, [0.5, -1, 0.25]],
    [2, [0.5, -1]],
  ] as const) {
    const file = aiff(declared, sound);
    assert.equal(await audioDurationSeconds(file), expected.length / RATE);
    assert.deepEqual(await samples(file), expected);
  }
});
