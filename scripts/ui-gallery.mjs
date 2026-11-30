// `make ui-gallery DATA=<data dir> OUT=<dir> [MIC=<wav>]`: every page and its main states at three
// widths, dark and light, from a temporary copy of a real data folder, as full-page PNGs and an
// `index.html` contact sheet in OUT. The installed app serves the copy on a free private port;
// Chromium runs muted, with MIC as its fake microphone when given. The server stops and the copy is
// removed at the end, also when a step fails or the run is interrupted.
//
// The scenes are STATES in ui-gallery-states.mjs; this file copies the data, serves it, drives the
// browser through them and writes the contact sheet.
import { constants } from 'node:fs';
import { chmod, cp, mkdir, mkdtemp, readdir, rm, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { isAbsolute, relative, resolve } from 'node:path';
import { parseArgs } from 'node:util';
import { spawnSync } from 'node:child_process';
import { chromium } from '@playwright/test';
import { MUTED, fakeMicrophoneArgs } from '../tests/e2e/browsers.mjs';
import { buildInstalledFrontend, startInstalledApp } from '../tests/e2e/installed-app.mjs';
import { STATES, Skip } from './ui-gallery-states.mjs';

const ROOT = resolve(import.meta.dirname, '..');
const WIDTHS = [
  { width: 390, height: 844 },
  { width: 1280, height: 800 },
  { width: 1920, height: 1080 },
];
const SCHEMES = ['dark', 'light'];
let stopping = false;

// The page's full width from just above `element` to just below it, in page coordinates. A clip
// of the full-page picture keeps the fixed header at the top of the page, off the section.
async function bandAround(page, element) {
  const box = await element.evaluate((node) => {
    const rect = node.getBoundingClientRect();
    return { top: rect.top + window.scrollY, height: rect.height };
  });
  const y = Math.max(0, box.top - 24);
  return { x: 0, y, width: page.viewportSize().width, height: box.top - y + box.height + 24 };
}

// Scrolls to the bottom and back so content drawn on scroll is in the full-page picture.
async function scrollThrough(page) {
  await page.evaluate(async () => {
    const step = window.innerHeight;
    for (let y = 0; y < document.documentElement.scrollHeight; y += step) {
      window.scrollTo(0, y);
      await new Promise((next) => requestAnimationFrame(() => setTimeout(next, 50)));
    }
    window.scrollTo(0, 0);
  });
  await page.waitForTimeout(300);
}

const inside = (child, parent) => {
  const path = relative(parent, child);
  return !path.startsWith('..') && !isAbsolute(path);
};

// Chromium's fake microphone plays its file from the start, in a loop. A recording that opens with
// silence would give the running take nothing to show, so the microphone gets a 16-bit WAV copy
// that starts at the first sound above -40 dBFS.
function voiceFrom(mic, wav) {
  const trim = spawnSync(
    'ffmpeg',
    [
      '-v',
      'error',
      '-y',
      '-i',
      mic,
      '-af',
      'silenceremove=start_periods=1:start_threshold=-40dB',
      '-ac',
      '1',
      '-c:a',
      'pcm_s16le',
      wav,
    ],
    { encoding: 'utf8' }
  );
  if (trim.error) throw new Error(`ffmpeg is needed to prepare MIC: ${trim.error.message}`);
  if (trim.status !== 0) throw new Error(`ffmpeg could not read MIC ${mic}:\n${trim.stderr}`);
  return wav;
}

function options() {
  const { values } = parseArgs({
    options: { data: { type: 'string' }, out: { type: 'string' }, mic: { type: 'string' } },
  });
  if (!values.data || !values.out)
    throw new Error('Usage: make ui-gallery DATA=<data dir> OUT=<dir> [MIC=<wav>]');
  const data = resolve(values.data);
  const out = resolve(values.out);
  const mic = values.mic ? resolve(values.mic) : null;
  if (inside(out, ROOT)) throw new Error(`OUT must be outside the repository: ${out}`);
  if (inside(out, data)) throw new Error(`OUT must be outside DATA: ${out}`);
  return { data, out, mic };
}

// The server writes into its data folder (jobs.db, practice.db), so the copy is made writable.
async function writable(dir) {
  await chmod(dir, 0o755);
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    const path = resolve(dir, entry.name);
    if (entry.isDirectory()) await writable(path);
    else if (entry.isFile()) await chmod(path, (await stat(path)).mode | 0o200);
  }
}

const escape = (text) => String(text).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

function contactSheet({ shots, meta }) {
  const surfaces = [...new Set(STATES.map((state) => state.surface))];
  const cell = (state, scheme, width) => {
    const shot = shots.get(`${state.name}|${scheme}|${width}`);
    const label = `${width} px`;
    if (shot?.file)
      return `<figure><a href="${escape(shot.file)}"><img loading="lazy" src="${escape(shot.file)}" alt="${escape(`${state.title}, ${scheme}, ${label}`)}"></a><figcaption>${label}</figcaption></figure>`;
    return `<figure class="missing"><div>${escape(shot?.skip ? `Skipped: ${shot.skip}` : `Failed: ${shot?.error ?? 'not run'}`)}</div><figcaption>${label}</figcaption></figure>`;
  };
  const sections = surfaces
    .map(
      (surface) =>
        `<section><h2>${escape(surface)}</h2>${STATES.filter((state) => state.surface === surface)
          .map(
            (state) => `
    <article id="${escape(state.name)}"><h3>${escape(state.title)}</h3>${SCHEMES.map(
      (scheme) => `
      <div class="row ${scheme}"><span class="scheme">${scheme}</span>${WIDTHS.map(({ width }) => cell(state, scheme, width)).join('')}</div>`
    ).join('')}
    </article>`
          )
          .join('')}</section>`
    )
    .join('');
  return `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>UI gallery</title>
<style>
:root { color-scheme: light dark; --bg: #f4f4f6; --fg: #17171c; --muted: #5d5d6b; --card: #fff; --line: #d9d9e0; }
@media (prefers-color-scheme: dark) { :root { --bg: #111116; --fg: #ececf1; --muted: #a0a0ad; --card: #1c1c23; --line: #33333d; } }
body { margin: 0; padding: 16px 24px 48px; background: var(--bg); color: var(--fg); font: 14px/1.4 system-ui, sans-serif; }
h1 { margin: 0 0 4px; } h2 { margin: 32px 0 8px; border-bottom: 1px solid var(--line); } h3 { margin: 16px 0 6px; }
.meta { color: var(--muted); margin: 0 0 8px; }
nav a { margin-right: 12px; color: inherit; }
.row { display: grid; grid-template-columns: 56px 1fr 2fr 2.5fr; gap: 12px; align-items: start; margin-bottom: 12px; }
.scheme { color: var(--muted); padding-top: 4px; }
figure { margin: 0; background: var(--card); border: 1px solid var(--line); border-radius: 6px; padding: 6px; }
figure img { display: block; width: 100%; max-height: 900px; object-fit: cover; object-position: top; }
figcaption { color: var(--muted); font-size: 12px; margin-top: 4px; }
.missing div { color: var(--muted); padding: 24px 8px; }
@media (max-width: 700px) { body { padding: 16px; } .row { grid-template-columns: 1fr; } }
</style></head><body>
<h1>UI gallery</h1>
<p class="meta">${escape(meta)}</p>
<nav>${surfaces.map((surface) => `<a href="#${escape(STATES.find((state) => state.surface === surface).name)}">${escape(surface)}</a>`).join('')}</nav>
${sections}
</body></html>
`;
}

async function shoot(browser, origin, mic, out, scheme, size, shots, log) {
  // A phone-width context is a touch screen, as a phone is.
  const context = await browser.newContext({
    viewport: size,
    colorScheme: scheme,
    reducedMotion: 'reduce',
    hasTouch: size.width < 600,
  });
  const page = await context.newPage();
  // Chromium ends the page's touch emulation at a full-page capture (pointer: coarse stops matching
  // and maxTouchPoints reads 0), so a touch screen turns it back on after each one.
  const touch = size.width < 600 ? await context.newCDPSession(page) : null;
  try {
    for (const state of STATES) {
      if (stopping) return;
      const key = `${state.name}|${scheme}|${size.width}`;
      const file = `${state.name}-${size.width}-${scheme}.png`;
      try {
        // A scene returns the element to shoot a band around, 'viewport' for the screen as it is, or nothing.
        const element = await state.run(page, { origin, mic });
        if (element === 'viewport' || (!element && state.viewport))
          await page.screenshot({ path: resolve(out, file) });
        else if (element)
          await page.screenshot({
            path: resolve(out, file),
            fullPage: true,
            clip: await bandAround(page, element),
          });
        else {
          await scrollThrough(page);
          await page.screenshot({ path: resolve(out, file), fullPage: true });
        }
        await touch?.send('Emulation.setTouchEmulationEnabled', {
          enabled: true,
          maxTouchPoints: 1,
        });
        shots.set(key, { file });
        log(`shot ${file}`);
      } catch (error) {
        if (error instanceof Skip) {
          shots.set(key, { skip: error.message });
          log(`skipped ${state.name} at ${size.width} px ${scheme}: ${error.message}`);
        } else {
          shots.set(key, { error: error.message.split('\n')[0] });
          log(
            `FAILED ${state.name} at ${size.width} px ${scheme}: ${error.message.split('\n')[0]}`
          );
        }
      }
    }
  } finally {
    await context.close();
  }
}

async function main() {
  const { data, out, mic } = options();
  if (!(await stat(data)).isDirectory()) throw new Error(`DATA is not a folder: ${data}`);
  if (mic) await stat(mic);
  await mkdir(out, { recursive: true });
  const started = Date.now();
  const log = (line) =>
    console.log(`[${((Date.now() - started) / 1000).toFixed(0).padStart(4)} s] ${line}`);

  const copy = await mkdtemp(resolve(tmpdir(), 'vocal-ui-gallery-'));
  let app = null;
  let browser = null;
  const cleanup = async () => {
    await browser?.close().catch(() => {});
    await app?.close();
    await rm(copy, { recursive: true, force: true });
  };
  const interrupted = () => {
    stopping = true;
    cleanup().finally(() => process.exit(130));
  };
  process.once('SIGINT', interrupted);
  process.once('SIGTERM', interrupted);

  const shots = new Map();
  try {
    const dataCopy = resolve(copy, 'data');
    // A copy-on-write clone where the file system has one, a plain copy elsewhere.
    await cp(data, dataCopy, { recursive: true, mode: constants.COPYFILE_FICLONE });
    await writable(dataCopy);
    log(`copied ${data} to ${dataCopy}`);
    const voice = mic && voiceFrom(mic, resolve(copy, 'microphone.wav'));
    if (voice) log(`microphone plays ${mic} from its first voiced sound`);
    // The data folder holds config.toml and preferences.json too, so it serves as both folders.
    buildInstalledFrontend();
    app = await startInstalledApp({ dataDir: dataCopy, configDir: dataCopy });
    log(`serving ${app.origin}`);
    browser = await chromium.launch({
      args: voice ? fakeMicrophoneArgs(voice) : MUTED.chromium.args,
    });
    for (const size of WIDTHS) {
      for (const scheme of SCHEMES)
        await shoot(browser, app.origin, mic, out, scheme, size, shots, log);
    }
  } finally {
    await cleanup();
    log('server stopped, copy removed');
  }

  const commit = spawnSync('git', ['rev-parse', '--short', 'HEAD'], {
    cwd: ROOT,
    encoding: 'utf8',
  }).stdout.trim();
  const seconds = ((Date.now() - started) / 1000).toFixed(0);
  const meta = `Commit ${commit}, data ${data}${mic ? `, microphone ${mic}` : ''}, ${new Date().toISOString().slice(0, 16).replace('T', ' ')} UTC, ${seconds} s.`;
  await writeFile(resolve(out, 'index.html'), contactSheet({ shots, meta }));
  const failed = [...shots.values()].filter((shot) => shot.error).length;
  const skipped = [...shots.values()].filter((shot) => shot.skip).length;
  log(
    `${shots.size - failed - skipped} shots, ${skipped} skipped, ${failed} failed; contact sheet ${resolve(out, 'index.html')}`
  );
  if (failed) process.exitCode = 1;
}

await main();
