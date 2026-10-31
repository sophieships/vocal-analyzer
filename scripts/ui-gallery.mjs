// `make ui-gallery DATA=<data dir> OUT=<dir> [MIC=<wav>]`: every page and its main states at three
// widths, dark and light, from a temporary copy of a real data folder, as full-page PNGs and an
// `index.html` contact sheet in OUT. The installed app serves the copy on a free private port;
// Chromium runs muted, with MIC as its fake microphone when given. The server stops and the copy is
// removed at the end, also when a step fails or the run is interrupted.
//
// STATES is the list of what is shot. Each entry runs on the page the previous entry left, once
// per width and colour scheme, so a state that needs another one first (the recap after a running
// take) follows it. An entry throws `Skip` when the data or the run cannot produce it.
import { constants } from 'node:fs';
import { chmod, cp, mkdir, mkdtemp, readdir, rm, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { isAbsolute, relative, resolve } from 'node:path';
import { parseArgs } from 'node:util';
import { spawnSync } from 'node:child_process';
import { chromium } from '@playwright/test';
import { MUTED, fakeMicrophoneArgs } from '../tests/e2e/browsers.mjs';
import { startInstalledApp } from '../tests/e2e/installed-app.mjs';

const ROOT = resolve(import.meta.dirname, '..');
const WIDTHS = [{ width: 390, height: 844 }, { width: 1280, height: 800 }, { width: 1920, height: 1080 }];
const SCHEMES = ['dark', 'light'];
const WAIT = 15_000;
const PRACTICE_RUN_MS = 8_000;

class Skip extends Error {}

let stopping = false;

const exact = { exact: true };
const isPhone = page => page.viewportSize().width < 600;

async function open(page, origin, hash) {
  // A hash-only change would be a same-document navigation and keep the last scene's state
  // (Select mode, an open sheet), so every scene starts from a fresh document.
  await page.goto('about:blank');
  await page.goto(`${origin}/${hash}`);
  await page.locator('body > aside.va-sidebar:visible, body > header.va-header:visible').first().waitFor({ timeout: WAIT });
  await page.waitForLoadState('networkidle');
}

// Settings sections behind a Summary row on a phone and open beside an index elsewhere
// (web/app/settings-index.ts). The browser-only ones stay hidden in the installed app.
const SETTINGS_SECTIONS = ['Display', 'Analysis defaults', 'Remote access', 'Layout and setup'];

function settingsSection(name) {
  return {
    surface: 'Settings',
    name: `settings-${name.toLowerCase().replaceAll(' ', '-')}`,
    title: `Settings — ${name}`,
    async run(page, { origin }) {
      await open(page, origin, '#settings');
      const section = page.getByRole('region', { name: new RegExp(`^${name}\\b`) });
      if (!await section.isVisible()) throw new Skip(`the ${name} section is not shown in this build`);
      if (isPhone(page)) {
        await section.getByRole('button').first().click();
        return undefined;
      }
      await page.locator('.va-settings__index').getByRole('button', { name, ...exact }).click();
      // Every section is open on a wider screen, so the whole page would repeat the index; the
      // band of the page around the section is the picture.
      return section;
    },
  };
}

const STATES = [
  { surface: 'Progress', name: 'progress', title: 'Progress',
    async run(page, { origin }) {
      await open(page, origin, '#progress');
      await page.locator('#progress-view h1').first().waitFor({ timeout: WAIT });
    } },
  { surface: 'Recordings', name: 'recordings-library', title: 'Recordings',
    async run(page, { origin }) {
      await open(page, origin, '#recordings');
      await page.getByRole('heading', { name: 'Recordings', level: 1 }).waitFor({ timeout: WAIT });
    } },
  { surface: 'Recordings', name: 'recordings-reading', title: 'Recordings — newest reading',
    async run(page, { origin }) {
      await open(page, origin, '#recordings');
      const rows = page.locator('.va-library .va-row__main');
      await page.getByRole('heading', { name: 'Recordings', level: 1 }).waitFor({ timeout: WAIT });
      if (!await rows.first().waitFor({ timeout: WAIT }).then(() => true, () => false)) throw new Skip('the library has no recording to open');
      // From 1024 px the list opens its latest recording by itself; narrower, the first row opens it.
      if (!/#recordings\/./.test(await page.evaluate(() => location.hash))) await rows.first().click();
      await page.locator('[data-block="reading"] .va-reading__title').waitFor({ timeout: 60_000 });
      await page.waitForLoadState('networkidle');
    } },
  { surface: 'Recordings', name: 'recordings-select', title: 'Recordings — Select, two selected',
    async run(page, { origin }) {
      await open(page, origin, '#recordings');
      await page.getByRole('button', { name: 'Select', ...exact }).click();
      const rows = page.locator('.va-library .va-row__main[role="checkbox"]');
      if (await rows.count() < 2) throw new Skip('the library has fewer than two recordings');
      await rows.nth(0).click();
      await rows.nth(1).click();
      await page.getByRole('toolbar', { name: 'Selected recordings' }).getByText('2 selected').waitFor({ timeout: WAIT });
    } },
  { surface: 'Recordings', name: 'recordings-delete-prompt', title: 'Recordings — delete prompt for one row',
    async run(page, { origin }) {
      await open(page, origin, '#recordings');
      await page.getByRole('heading', { name: 'Recordings', level: 1 }).waitFor({ timeout: WAIT });
      const trash = page.locator('.va-library .va-row__delete').first();
      if (!await trash.waitFor({ timeout: WAIT }).then(() => true, () => false)) throw new Skip('the library has no recording to delete');
      await trash.click();
      await page.getByRole('dialog', { name: 'Delete this recording?' }).waitFor({ timeout: WAIT });
    } },
  { surface: 'Practice', name: 'practice-idle', title: 'Practice — idle',
    async run(page, { origin }) {
      await open(page, origin, '#practice');
      await page.getByRole('button', { name: 'Start', ...exact }).first().waitFor({ timeout: WAIT });
    } },
  // A running take fills the screen with fixed parts, which a full-page picture scatters, so it is
  // shot as the screen shows it.
  { surface: 'Practice', name: 'practice-running', title: 'Practice — running in Guide', viewport: true,
    async run(page, { origin, mic }) {
      if (!mic) throw new Skip('no MIC was given, so there is no voice to capture');
      const pitch = page.locator('#practice-view .va-gauge[data-metric="pitch"] .lg-value');
      await open(page, origin, '#practice');
      await page.getByRole('group', { name: 'Feedback', ...exact }).getByRole('button', { name: 'Guide', ...exact }).click();
      await page.getByRole('button', { name: 'Start', ...exact }).first().click();
      const transport = page.locator('#practice-view .va-transport');
      await transport.getByText('Recording', exact).waitFor({ timeout: WAIT });
      await page.waitForTimeout(PRACTICE_RUN_MS);
      if (!/\d/.test(await pitch.textContent() ?? '')) throw new Error(`no pitch read after ${PRACTICE_RUN_MS / 1000} s of MIC`);
    } },
  { surface: 'Practice', name: 'practice-recap', title: 'Practice — recap after Stop',
    async run(page, { mic }) {
      if (!mic) throw new Skip('no MIC was given, so no take ran');
      const transport = page.locator('#practice-view .va-transport');
      if (await transport.getAttribute('data-running') === null) throw new Skip('no take is running to stop');
      await transport.getByRole('button', { name: 'Stop', ...exact }).click();
      await page.locator('#practice-view [data-block="summary"]').waitFor({ timeout: 60_000 });
    } },
  { surface: 'Settings', name: 'settings', title: 'Settings',
    async run(page, { origin }) {
      await open(page, origin, '#settings');
      await page.getByRole('heading', { name: 'Settings', level: 1 }).waitFor({ timeout: WAIT });
    } },
  ...SETTINGS_SECTIONS.map(settingsSection),
  { surface: 'Settings', name: 'settings-benchmarks', title: 'Settings — Benchmarks',
    async run(page, { origin }) {
      await open(page, origin, '#benchmarks');
      await page.getByRole('heading', { name: 'Benchmark Dashboard' }).waitFor({ timeout: WAIT });
    } },
  // A data folder with a profile chosen never opens first run on its own; Settings reopens it.
  { surface: 'First run', name: 'first-run', title: 'First run',
    async run(page, { origin }) {
      await open(page, origin, '#settings');
      await page.getByRole('button', { name: 'Run first-time setup again', ...exact }).click();
      await page.getByRole('heading', { level: 1, name: 'Choose a starting point' }).waitFor({ timeout: WAIT });
    } },
];

// The page's full width from just above `element` to just below it, in page coordinates. A clip
// of the full-page picture keeps the fixed header at the top of the page, off the section.
async function bandAround(page, element) {
  const box = await element.evaluate(node => {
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
      await new Promise(next => requestAnimationFrame(() => setTimeout(next, 50)));
    }
    window.scrollTo(0, 0);
  });
  await page.waitForTimeout(300);
}

const inside = (child, parent) => { const path = relative(parent, child); return !path.startsWith('..') && !isAbsolute(path); };

// Chromium's fake microphone plays its file from the start, in a loop. A recording that opens with
// silence would give the running take nothing to show, so the microphone gets a 16-bit WAV copy
// that starts at the first sound above -40 dBFS.
function voiceFrom(mic, wav) {
  const trim = spawnSync('ffmpeg', ['-v', 'error', '-y', '-i', mic, '-af', 'silenceremove=start_periods=1:start_threshold=-40dB',
    '-ac', '1', '-c:a', 'pcm_s16le', wav], { encoding: 'utf8' });
  if (trim.error) throw new Error(`ffmpeg is needed to prepare MIC: ${trim.error.message}`);
  if (trim.status !== 0) throw new Error(`ffmpeg could not read MIC ${mic}:\n${trim.stderr}`);
  return wav;
}

function options() {
  const { values } = parseArgs({ options: { data: { type: 'string' }, out: { type: 'string' }, mic: { type: 'string' } } });
  if (!values.data || !values.out) throw new Error('Usage: make ui-gallery DATA=<data dir> OUT=<dir> [MIC=<wav>]');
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

const escape = text => String(text).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);

function contactSheet({ shots, meta }) {
  const surfaces = [...new Set(STATES.map(state => state.surface))];
  const cell = (state, scheme, width) => {
    const shot = shots.get(`${state.name}|${scheme}|${width}`);
    const label = `${width} px`;
    if (shot?.file) return `<figure><a href="${escape(shot.file)}"><img loading="lazy" src="${escape(shot.file)}" alt="${escape(`${state.title}, ${scheme}, ${label}`)}"></a><figcaption>${label}</figcaption></figure>`;
    return `<figure class="missing"><div>${escape(shot?.skip ? `Skipped: ${shot.skip}` : `Failed: ${shot?.error ?? 'not run'}`)}</div><figcaption>${label}</figcaption></figure>`;
  };
  const sections = surfaces.map(surface => `<section><h2>${escape(surface)}</h2>${STATES.filter(state => state.surface === surface).map(state => `
    <article id="${escape(state.name)}"><h3>${escape(state.title)}</h3>${SCHEMES.map(scheme => `
      <div class="row ${scheme}"><span class="scheme">${scheme}</span>${WIDTHS.map(({ width }) => cell(state, scheme, width)).join('')}</div>`).join('')}
    </article>`).join('')}</section>`).join('');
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
<nav>${surfaces.map(surface => `<a href="#${escape(STATES.find(state => state.surface === surface).name)}">${escape(surface)}</a>`).join('')}</nav>
${sections}
</body></html>
`;
}

async function shoot(browser, origin, mic, out, scheme, size, shots, log) {
  const context = await browser.newContext({ viewport: size, colorScheme: scheme, reducedMotion: 'reduce' });
  const page = await context.newPage();
  try {
    for (const state of STATES) {
      if (stopping) return;
      const key = `${state.name}|${scheme}|${size.width}`;
      const file = `${state.name}-${size.width}-${scheme}.png`;
      try {
        const element = await state.run(page, { origin, mic });
        if (element) await page.screenshot({ path: resolve(out, file), fullPage: true, clip: await bandAround(page, element) });
        else if (state.viewport) await page.screenshot({ path: resolve(out, file) });
        else {
          await scrollThrough(page);
          await page.screenshot({ path: resolve(out, file), fullPage: true });
        }
        shots.set(key, { file });
        log(`shot ${file}`);
      } catch (error) {
        if (error instanceof Skip) {
          shots.set(key, { skip: error.message });
          log(`skipped ${state.name} at ${size.width} px ${scheme}: ${error.message}`);
        } else {
          shots.set(key, { error: error.message.split('\n')[0] });
          log(`FAILED ${state.name} at ${size.width} px ${scheme}: ${error.message.split('\n')[0]}`);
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
  const log = line => console.log(`[${((Date.now() - started) / 1000).toFixed(0).padStart(4)} s] ${line}`);

  const copy = await mkdtemp(resolve(tmpdir(), 'vocal-ui-gallery-'));
  let app = null;
  let browser = null;
  const cleanup = async () => {
    await browser?.close().catch(() => {});
    await app?.close();
    await rm(copy, { recursive: true, force: true });
  };
  const interrupted = () => { stopping = true; cleanup().finally(() => process.exit(130)); };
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
    app = await startInstalledApp({ dataDir: dataCopy, configDir: dataCopy });
    log(`serving ${app.origin}`);
    browser = await chromium.launch({ args: voice ? fakeMicrophoneArgs(voice) : MUTED.chromium.args });
    for (const size of WIDTHS) {
      for (const scheme of SCHEMES) await shoot(browser, app.origin, mic, out, scheme, size, shots, log);
    }
  } finally {
    await cleanup();
    log('server stopped, copy removed');
  }

  const commit = spawnSync('git', ['rev-parse', '--short', 'HEAD'], { cwd: ROOT, encoding: 'utf8' }).stdout.trim();
  const seconds = ((Date.now() - started) / 1000).toFixed(0);
  const meta = `Commit ${commit}, data ${data}${mic ? `, microphone ${mic}` : ''}, ${new Date().toISOString().slice(0, 16).replace('T', ' ')} UTC, ${seconds} s.`;
  await writeFile(resolve(out, 'index.html'), contactSheet({ shots, meta }));
  const failed = [...shots.values()].filter(shot => shot.error).length;
  const skipped = [...shots.values()].filter(shot => shot.skip).length;
  log(`${shots.size - failed - skipped} shots, ${skipped} skipped, ${failed} failed; contact sheet ${resolve(out, 'index.html')}`);
  if (failed) process.exitCode = 1;
}

await main();
