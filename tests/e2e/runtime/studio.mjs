// Steps through the application that the acoustic runtime tests share.
import { expect } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { ROOT } from '../release-fixture.mjs';
import { agreeToRuntimeDownload } from '../releases.mjs';

// CMU Arctic SLT utterance a0001, and the same recording as stereo 44.1 kHz MP3 (spikes/fixtures/README.md).
export const SPEECH_WAV = resolve(ROOT, 'spikes/fixtures/cmu-slt-a0001.wav');
export const SPEECH_MP3 = resolve(ROOT, 'spikes/fixtures/cmu-slt-a0001-stereo-44100.mp3');
// The speaker's median pitch lies in this range whichever file or engine decodes the recording.
export const SPEECH_MEDIAN_HZ = [170, 210];

// The speech recording repeated `times` over, as a file for `setInputFiles`, for an analysis that
// runs long enough for another tab to act while it runs. The fixture's header is the canonical
// 44-byte PCM header.
export function repeatedSpeech(times) {
  const wav = readFileSync(SPEECH_WAV);
  const data = wav.subarray(44);
  const header = Buffer.from(wav.subarray(0, 44));
  header.writeUInt32LE(36 + data.length * times, 4);
  header.writeUInt32LE(data.length * times, 40);
  return { name: 'repeated-speech.wav', mimeType: 'audio/wav', buffer: Buffer.concat([header, ...Array(times).fill(data)]) };
}

export const libraryRows = page => page.getByRole('complementary', { name: 'Recording library' }).getByRole('listitem');

export async function upload(page, file) {
  await page.evaluate(() => { location.hash = '#analyze'; });
  await page.locator('#file-input').setInputFiles(file);
  await agreeToRuntimeDownload(page, 'analyze', page.locator('#status-text').filter({ hasText: /recording|analy/i }));
}

// Uploads `file` in Studio, waits for the report and returns its median pitch in Hz. The first
// analysis in a browser profile also downloads the runtime.
export async function analyze(page, file) {
  await upload(page, file);
  await expect(page.locator('#studio-top')).toContainText(/Median pitch\s*\d+\s*Hz/i, { timeout: 240_000 });
  return medianPitch(page);
}

// The median pitch that the open report shows, in Hz.
export async function medianPitch(page) {
  const top = page.locator('#studio-top');
  await expect(top).toContainText(/Median pitch\s*\d+\s*Hz/i);
  return Number(/Median pitch\s*(\d+)\s*Hz/i.exec(await top.innerText())[1]);
}

export function expectSpeechMedian(hz) {
  expect(hz).toBeGreaterThanOrEqual(SPEECH_MEDIAN_HZ[0]);
  expect(hz).toBeLessThanOrEqual(SPEECH_MEDIAN_HZ[1]);
}

// Studio plays audio through an element that is not in the document; this records every media
// element that starts playing so a test can read its position.
export async function recordPlayback(context) {
  await context.addInitScript(() => {
    const play = HTMLMediaElement.prototype.play;
    window.playedMedia = [];
    HTMLMediaElement.prototype.play = function () {
      window.playedMedia.push(this);
      return play.call(this);
    };
  });
}

// The Studio status line once the open report has finished rendering; rendering enables Re-analyze
// and then writes any warnings to the status line.
export async function reportStatus(page) {
  await expect(page.locator('#reanalyze-btn')).toBeEnabled();
  return page.locator('#status-text');
}

export const openSettings = page => page.evaluate(() => { location.hash = '#settings'; });

// The Settings controls of the release's analysis runtime package.
export const runtimePackage = page => page.locator('[data-package]').filter({ has: page.getByRole('heading', { name: 'Analysis runtime', exact: true }) });

// Plays the open recording and waits until its playback position has advanced past one second.
export async function expectPlayback(page) {
  await page.getByRole('button', { name: 'Play or pause' }).click();
  await expect.poll(() => page.evaluate(() => Math.max(0, ...window.playedMedia.map(media => media.error ? 0 : media.currentTime)))).toBeGreaterThan(1);
  await expect(page.locator('#time-display')).toHaveText(/^00:0[1-9] \/ 00:03$/);
}
