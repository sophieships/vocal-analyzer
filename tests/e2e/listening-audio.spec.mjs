import { spawnSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { build } from 'esbuild';
import { expect, test } from './fixtures.mjs';
import { SPEECH_WAV } from './runtime/studio.mjs';
import { silentWav } from './seed.mjs';

// Render the production decoder and playback graph into memory. Offline contexts
// render once, so each selection gets a fresh pair with the same two recordings.
async function render(page, waves) {
  const { outputFiles } = await build({
    entryPoints: ['web/app/practice/listening-audio.ts'],
    bundle: true,
    write: false,
    globalName: 'listening',
  });
  await page.addScriptTag({ content: outputFiles[0].text });
  const outputs = await page.evaluate(
    async (files) => {
      const clips = files.map((file) => ({ blob: new Blob([Uint8Array.fromBase64(file)]) }));
      const result = [];
      for (const index of [0, 1]) {
        const frames = (clips[index].blob.size - 44) / 2;
        // One extra render block lets even an exactly aligned source emit "ended".
        const context = new OfflineAudioContext(1, frames + 128, 16000);
        window.AudioContext = function () {
          return context;
        };
        // Offline rendering has no autoplay lock or audio device to close.
        context.resume = async () => {};
        context.close = async () => {};
        const pair = await window.listening.preparePair(clips, new AbortController().signal);
        if (!pair.matched) throw new Error('Expected level matching');
        const ended = new Promise((resolve, reject) => pair.play(index, resolve, reject));
        await Promise.resolve();
        const audio = await context.startRendering();
        await ended;
        pair.stop();
        result.push(new Uint8Array(audio.getChannelData(0).buffer, 0, frames * 4).toBase64());
      }
      return result;
    },
    waves.map((wave) => wave.toString('base64'))
  );
  return outputs.map((output) => {
    const bytes = Buffer.from(output, 'base64');
    return new Float32Array(bytes.buffer, bytes.byteOffset, bytes.length / 4);
  });
}

function level(samples) {
  const energy = samples.reduce((sum, value) => sum + value * value, 0);
  return 10 * Math.log10(energy / samples.length);
}

function loudness(samples) {
  const result = spawnSync(
    'ffmpeg',
    ['-f', 'f32le', '-ar', '16000', '-ac', '1', '-i', '-', '-af', 'ebur128', '-f', 'null', '-'],
    { input: samples, encoding: 'utf8' }
  );
  if (result.error?.code === 'ENOENT') return null;
  expect(result.status, result.stderr).toBe(0);
  const match = result.stderr.match(/^\s*I:\s*(-?[\d.]+) LUFS/m);
  return Number(match[1]);
}

test('Blind clips 18 dB apart play at the quieter speech level', async ({ page }) => {
  const speech = readFileSync(SPEECH_WAV);
  const quiet = Buffer.from(speech);
  // Opposite polarities distinguish A from B even when they sound equally loud.
  for (let i = 44; i < quiet.length; i += 2) quiet.writeInt16LE(-speech.readInt16LE(i) / 8, i);
  const [a, b] = await render(page, [speech, quiet]);
  expect(level(a)).toBeCloseTo(-36.9, 0);
  expect(Math.abs(level(a) - level(b))).toBeLessThanOrEqual(0.5);
  expect(a.every((sample, i) => Math.abs(sample + b[i]) < 0.0001)).toBe(true);
  // FFmpeg is optional on machines running the standard browser suite.
  const lufs = loudness(a);
  if (lufs !== null) expect(Math.abs(lufs - loudness(b))).toBeLessThanOrEqual(0.5);
});

test('a full-scale transient limits both clips while preserving the selected sound', async ({
  page,
}) => {
  const { buffer: pulse } = silentWav();
  pulse.writeInt16LE(-32768, 44 + 8000 * 2);
  const { buffer: square } = silentWav();
  for (let i = 44; i < square.length; i += 2)
    square.writeInt16LE((i - 44) % 160 < 80 ? 8192 : -8192, i);
  const [a, b] = await render(page, [pulse, square]);
  expect(a[8000]).toBeCloseTo(-0.98, 5);
  expect(b[0]).toBeGreaterThan(0);
  expect(b[40]).toBeLessThan(0);
  expect(Math.abs(level(a) - level(b))).toBeLessThanOrEqual(0.5);
  for (const clip of [a, b])
    expect(clip.every((sample) => Math.abs(sample) <= Math.fround(0.98))).toBe(true);
});
