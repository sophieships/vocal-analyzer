// Steps through the application that the acoustic runtime tests share.
import { expect } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { ROOT } from '../release-fixture.mjs';
import { agreeToRuntimeDownload, startPracticeTake } from '../releases.mjs';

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

// The recordings listed; an Undo bar standing in a deleted row's place is not one.
export const libraryRows = page => page.getByRole('region', { name: 'Library' }).getByRole('listitem')
  .filter({ hasNot: page.locator('.va-undo') });

export async function upload(page, file) {
  await page.evaluate(() => { location.hash = '#studio'; });
  await page.locator('#file-input').setInputFiles(file);
  await agreeToRuntimeDownload(page, 'analyze', page.locator('#studio-notices').locator('.va-notice--progress, .va-notice--error'));
}

// Uploads `file` in Studio, waits for the report and returns its median pitch in Hz. The first
// analysis in a browser profile also downloads the runtime.
export async function analyze(page, file) {
  await upload(page, file);
  await expect(pitchValue(page)).toHaveText(/^\d+ Hz$/, { timeout: 240_000 });
  return medianPitch(page);
}

// The median pitch that the open report shows, in Hz.
export async function medianPitch(page) {
  await expect(pitchValue(page)).toHaveText(/^\d+ Hz$/);
  return Number(/^(\d+) Hz$/.exec(await pitchValue(page).innerText())[1]);
}

// The number on the reading's pitch scale: the median pitch.
function pitchValue(page) {
  return page.locator('#studio-top .va-band-scale[data-metric="pitch"] .bs-value');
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

// The Studio's notices once the open report has finished rendering; rendering enables Re-analyze
// and then shows a notice for any part that did not draw.
export async function reportNotices(page) {
  await expect(page.locator('#reanalyze-btn')).toBeEnabled();
  return page.locator('#studio-notices .va-notice');
}

export const openSettings = page => page.evaluate(() => { location.hash = '#settings'; });

// The Settings controls of the release's analysis runtime package.
export const runtimePackage = page => page.locator('[data-package]').filter({ has: page.getByRole('heading', { name: 'Analysis runtime', exact: true }) });

// Plays the open recording and waits until its playback position has advanced past one second.
export async function expectPlayback(page) {
  const player = page.getByRole('region', { name: 'Player' });
  await player.getByRole('button', { name: 'Play', exact: true }).click();
  await expect.poll(() => page.evaluate(() => Math.max(0, ...window.playedMedia.map(media => media.error ? 0 : media.currentTime)))).toBeGreaterThan(1);
  await expect(player.locator('.va-player__now')).toHaveText(/^0:0[1-3]$/);
  await expect(player.locator('.va-player__total')).toHaveText('0:03');
}

// Records a Practice take of three seconds from the fake microphone, saves it and waits until its
// full analysis is ready. Needs a browser with a fake microphone.
export async function savePracticeTake(page) {
  await startPracticeTake(page);
  await expect(page.getByText('Listening…')).toBeVisible();
  // A take shorter than one second of audio is not kept; wait for three seconds of it. The hidden
  // Studio view can show a matching duration of an analyzed recording, so only shown text counts.
  await expect(page.getByText(/^0:0[3-9]$/).filter({ visible: true }).first()).toBeVisible();
  await page.getByRole('button', { name: 'Stop' }).click();
  const recap = page.locator('[data-block="summary"]');
  await expect(recap.getByText('Take recap')).toBeVisible();
  await recap.getByRole('button', { name: 'Save and analyze' }).click();
  await expect(page.getByText('Saved — the full analysis is ready.')).toBeVisible();
}

// The practice log's row of the one saved free-practice take on Home, once Home lists exactly one.
export async function practiceLogRow(page) {
  await page.evaluate(() => { location.hash = '#home'; });
  const recordings = page.locator('[data-block="recordings"]');
  await expect(recordings.getByRole('button', { name: 'More actions for Free practice' })).toHaveCount(1);
  return recordings.locator('.va-row', { has: page.getByRole('button', { name: 'More actions for Free practice' }) });
}

// The names of the recording files in the application's directory of the origin private file
// system (web/app/storage/README.md).
export const recordingFiles = page => page.evaluate(async () => {
  const directory = await (await navigator.storage.getDirectory()).getDirectoryHandle('vocal-analyzer');
  const names = [];
  for await (const name of directory.keys()) names.push(name);
  return names;
});
