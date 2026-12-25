// Rehearses updating the browser version from each published release to this checkout, with a year
// of data in the browser: a normal update, updates cut short, and going back a version.
import { mkdirSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect as baseExpect, test } from '@playwright/test';
import {
  HELD,
  YEAR,
  compare,
  copyProfile,
  counts,
  currentRelease,
  holdUpgrade,
  killBrowser,
  newProfile,
  openBrowser,
  publishedRelease,
  removeWork,
  snapshot,
  yearBackup,
} from './browser-lab.mjs';
import { openInstalledApplication, site, takeLogged, update } from '../releases.mjs';
import {
  SPEECH_MP3,
  SPEECH_WAV,
  libraryRows,
  medianPitch,
  repeatedSpeech,
} from '../runtime/studio.mjs';
import { confirmRestore } from '../seed.mjs';

// Long enough for a busy machine, short enough that a stuck page is reported and not waited for.
const expect = baseExpect.configure({ timeout: 15_000 });

// The version of the recording store each release wrote.
const RELEASES = { 'v0.3.0': 6, 'v0.4.0': 7 };
const CURRENT_STORE = 7;
const MAIN_PAGES = ['home', 'practice', 'recordings', 'progress', 'settings'];

const storeVersion = (page) =>
  page.evaluate(
    async () => (await indexedDB.databases()).find(({ name }) => name === 'vocal-analyzer')?.version
  );
const go = (page, hash) =>
  page.evaluate((next) => {
    location.hash = next;
  }, `#${hash}`);
const shown = (page) => page.evaluate(() => document.body.innerText.replace(/\s*\n\s*/g, ' | '));
const report = (title, value) =>
  console.log(`  ${title}: ${typeof value === 'string' ? value : JSON.stringify(value)}`);

test.skip(
  process.env.VOCAL_ANALYZER_RUN_REHEARSAL !== '1',
  'The rehearsal runs only when it is asked for'
);

// A year of use, entered through the release's own Settings, Recordings and Practice.
async function live(page, url, asks) {
  page.setDefaultTimeout(10_000);
  await openInstalledApplication(page, `${url}#settings`);
  await page.getByLabel('Backup file').setInputFiles(yearBackup());
  await confirmRestore(page);
  const sessions = () =>
    page.evaluate(async () => {
      const db = await new Promise((resolve) => {
        indexedDB.open('vocal-analyzer').onsuccess = ({ target }) => resolve(target.result);
      });
      const count = await new Promise((resolve) => {
        db.transaction('sessions').objectStore('sessions').count().onsuccess = ({ target }) =>
          resolve(target.result);
      });
      db.close();
      return count;
    });
  await expect.poll(sessions).toBe(YEAR.recordings);

  // Three recordings the release analyzes itself, so its own jobs and reports are in the store.
  await go(page, 'recordings');
  for (const [n, file] of [SPEECH_WAV, SPEECH_MP3, repeatedSpeech(2)].entries()) {
    await go(page, 'recordings');
    await page.locator('#file-input').setInputFiles(file);
    // Releases before the bundled analyzer ask once before they download it.
    if (asks && n === 0) await page.getByRole('button', { name: 'Download and continue' }).click();
    await expect.poll(sessions).toBe(YEAR.recordings + n + 1);
  }

  // One word corrected by hand, and one recording deleted.
  await go(page, 'recordings/5e551000-0000-4000-8000-000000000062');
  await page.locator('.va-trow__word').getByText('Steels,', { exact: true }).click();
  const words = page.getByRole('textbox', { name: /^Words/ });
  await words.fill('Author of The Danger Trail, Philip Stüle, etc.');
  await words.press('Escape');
  await expect(page.locator('.va-trow__word.is-changed')).toHaveText(['Stüle,']);
  await go(page, 'recordings');
  await libraryRows(page)
    .getByRole('button', { name: /^Delete/ })
    .nth(5)
    .click();
  // A release that asks before a delete has its question answered.
  await page
    .getByRole('dialog')
    .getByRole('button', { name: /^Delete/ })
    .click({ timeout: 1_500 })
    .catch(() => {});
  // Leaving the page sends a delete that could still be undone.
  await go(page, 'home');
  await expect.poll(sessions).toBe(YEAR.recordings + 2);

  // One Practice take from the microphone, saved and analyzed.
  await go(page, 'practice');
  await page.getByRole('button', { name: 'Start', exact: true }).click();
  await takeLogged(page);
  await page.getByRole('button', { name: 'Stop', exact: true }).click();
  await page.getByRole('button', { name: 'Save and analyze', exact: true }).click();
  await expect.poll(sessions).toBe(YEAR.recordings + 3);
  await go(page, 'home');
}

// Opens every main page and every recording; answers what each unreadable recording showed.
async function readEverything(page, snap) {
  const seen = {};
  for (const hash of MAIN_PAGES) {
    await go(page, hash);
    await page.waitForTimeout(400);
    seen[hash] = (await shown(page)).length;
  }
  await go(page, 'recordings');
  const sessions = Object.values(snap.databases['vocal-analyzer'].stores.sessions);
  await expect(page.getByRole('region', { name: 'Recordings' })).toBeVisible();
  const unreadable = [];
  for (const { session } of sessions) {
    const result = session.result.$blob?.json ?? session.result;
    await go(page, `recordings/${session.id}`);
    try {
      const value = page.locator('#studio-top .va-band-scale[data-metric="pitch"] .bs-value');
      await expect(value).toHaveText(`${Math.round(result.analysis.pitch.median)} Hz`, {
        timeout: 5_000,
      });
    } catch {
      unreadable.push([session.id, (await shown(page)).slice(0, 300)]);
    }
  }
  return { seen, unreadable, recordings: sessions.length };
}

async function plays(page, id) {
  await go(page, `recordings/${id}`);
  await page.evaluate(() => {
    window.playedMedia = [];
  });
  await page
    .getByRole('region', { name: 'Player' })
    .getByRole('button', { name: 'Play', exact: true })
    .click();
  await expect
    .poll(
      () =>
        page.evaluate(() =>
          Math.max(0, ...window.playedMedia.map((media) => (media.error ? 0 : media.currentTime)))
        ),
      { timeout: 10_000 }
    )
    .toBeGreaterThan(0.3);
}

let current;
test.beforeAll(async () => {
  test.setTimeout(240_000);
  current = await currentRelease();
});
test.afterAll(removeWork);

for (const [tag, version] of Object.entries(RELEASES)) {
  test.describe(tag, () => {
    let server, old, seeded, before, upgraded, executablePath;

    test.beforeAll(async ({}, info) => {
      test.setTimeout(240_000);
      ({ executablePath } = info.config.metadata);
      old = await publishedRelease(tag);
      server = await site(old);
      seeded = newProfile(tag);
      const browser = await openBrowser(seeded, executablePath);
      const page = await browser.context.newPage();
      try {
        await live(page, server.url, version < 7);
        await page.waitForTimeout(500);
        before = await snapshot(page);
      } catch (error) {
        report(`${tag} seeding stopped at`, await shown(page).catch(() => '(no page)'));
        throw error;
      } finally {
        await browser.context.close();
      }
      report(`${tag} seeded`, counts(before));
      report(`${tag} problems while seeding`, browser.problems);
      expect(before.databases['vocal-analyzer'].version).toBe(version);
    });
    test.afterAll(() => server?.close());

    // Opens a copy of the seeded profile, lets the update install, and leaves no page of the old one.
    async function installed(name, init) {
      await server.deploy(old);
      const browser = await openBrowser(copyProfile(seeded, name), executablePath, init);
      await server.deploy(current);
      const page = await browser.context.newPage();
      await openInstalledApplication(page, server.url);
      await expect
        .poll(() =>
          page.evaluate(async () =>
            Boolean((await navigator.serviceWorker.getRegistration())?.waiting)
          )
        )
        .toBe(true);
      await page.close();
      return browser;
    }
    const opened = async ({ context }) => {
      const page = await context.newPage();
      await openInstalledApplication(page, server.url);
      return page;
    };
    // Opens the updated application until its store's upgrade is held. The browser may let the old
    // version answer a page opened just after the last one closed, so such a page is closed again.
    async function openHeld({ context }) {
      for (let attempt = 0; attempt < 5; attempt++) {
        const held = context
          .waitForEvent('console', {
            predicate: (message) => message.text().startsWith(HELD),
            timeout: 6_000,
          })
          .catch(() => null);
        const page = await context.newPage();
        page.goto(server.url).catch(() => {});
        const message = await held;
        if (message) {
          report('held', message.text());
          return page;
        }
        await page.close();
      }
      throw new Error('The upgrade never started');
    }
    // Opens the updated application until its store is current, as a person who tries again does.
    async function recovered(browser) {
      const page = await opened(browser);
      await expect.poll(() => storeVersion(page), { timeout: 20_000 }).toBe(CURRENT_STORE);
      await go(page, 'recordings');
      await expect(libraryRows(page).first()).toBeVisible({ timeout: 20_000 });
      const lines = compare(before, await snapshot(page));
      expect(lines.filter((line) => /LOST|files:.*changed/.test(line))).toEqual([]);
      return lines;
    }

    test('a normal update keeps every row and file', async ({}, info) => {
      const browser = await openBrowser(copyProfile(seeded, 'normal'), executablePath);
      try {
        const first = await browser.context.newPage();
        await openInstalledApplication(first, server.url);
        const page = await update(browser.context, first, server, current);
        await expect.poll(() => storeVersion(page), { timeout: 20_000 }).toBe(CURRENT_STORE);
        const after = await snapshot(page);
        report(`${tag} after the update`, compare(before, after));
        const read = await readEverything(page, after);
        report(`${tag} pages`, read);
        const ids = Object.values(after.databases['vocal-analyzer'].stores.sessions)
          .filter(({ session }) => session.has_audio)
          .map(({ session }) => session.id);
        for (const id of [ids[0], ids[40], ids.at(-1)]) await plays(page, id);
        await go(page, `recordings/${ids[0]}/vs/${ids[30]}`);
        await expect(page.locator('#studio-compare')).toBeVisible();
        await page.waitForTimeout(500);
        report(`${tag} compare`, (await page.locator('#studio-compare').innerText()).slice(0, 200));
        const last = await snapshot(page);
        report(`${tag} after every page`, compare(after, last));
        report(`${tag} problems`, [...new Set(browser.problems)]);
        mkdirSync(info.outputDir, { recursive: true });
        for (const [name, snap] of Object.entries({ before, after, last }))
          writeFileSync(resolve(info.outputDir, `${name}.json`), JSON.stringify(snap));
        expect(read.unreadable).toEqual([]);
        // A goal chosen before the store kept when it was chosen is dated once, at the update.
        const config = '"app-config"';
        const settings = before.databases['vocal-analyzer'].stores.settings;
        if (settings[config].goal_set_at === undefined)
          settings[config].goal_set_at = expect.any(Number);
        for (const name of [
          'sessions',
          'settings',
          'preferences',
          'tombstones',
          'practice_tombstones',
        ])
          expect(last.databases['vocal-analyzer'].stores[name], name).toEqual(
            before.databases['vocal-analyzer'].stores[name]
          );
        expect(last.files).toEqual(before.files);
      } finally {
        await browser.context.close();
      }
    });

    if (version < CURRENT_STORE) {
      for (const write of [0, 30, 74]) {
        test(`the browser dies after ${write} writes of the store's upgrade`, async () => {
          const browser = await installed('kill', holdUpgrade({ write, hold: 'block' }));
          await openHeld(browser);
          killBrowser(browser);
          await browser.context.close().catch(() => {});
          const again = await openBrowser(browser.profile, executablePath);
          try {
            report(`${tag} killed after ${write} writes`, await recovered(again));
          } finally {
            await again.context.close();
          }
        });
      }

      for (const way of ['close', 'reload']) {
        test(`a page ${way} while the store's upgrade runs`, async () => {
          const browser = await installed(way, holdUpgrade({ write: 5, hold: 'spin' }));
          try {
            const page = await openHeld(browser);
            await page.waitForTimeout(500);
            if (way === 'close') await page.close();
            else await page.reload({ waitUntil: 'commit' });
            report(`${tag} ${way}`, await recovered(browser));
          } finally {
            await browser.context.close();
          }
        });
      }

      for (const frozen of [false, true]) {
        test(`a tab of the old version stays open${frozen ? ' and does not answer' : ''}`, async () => {
          await server.deploy(old);
          const browser = await openBrowser(copyProfile(seeded, 'tabs'), executablePath);
          try {
            const oldTab = await opened(browser);
            await go(oldTab, 'recordings');
            await expect(libraryRows(oldTab).first()).toBeVisible();
            await server.deploy(current);
            const busy = frozen
              ? oldTab.evaluate(() => {
                  const until = performance.now() + 12_000;
                  while (performance.now() < until);
                })
              : null;
            // Shift+Reload goes past the service worker, so this tab runs the new version while the
            // old tab still holds the store.
            const newTab = await browser.context.newPage();
            await newTab.goto('about:blank');
            const session = await browser.context.newCDPSession(newTab);
            await session.send('Network.enable');
            await session.send('Network.setBypassServiceWorker', { bypass: true });
            await newTab.goto(`${server.url}#recordings`, { waitUntil: 'commit' });
            await newTab.waitForTimeout(4_000);
            report(
              `${tag} new tab, old one ${frozen ? 'frozen' : 'open'}`,
              (await shown(newTab)).slice(0, 700)
            );
            await busy;
            await oldTab.bringToFront();
            await go(oldTab, 'progress');
            await oldTab.waitForTimeout(1_000);
            await go(oldTab, 'recordings/5e551000-0000-4000-8000-000000000003');
            await oldTab.waitForTimeout(1_000);
            report(`${tag} old tab then`, (await shown(oldTab)).slice(0, 700));
            await oldTab.close();
            await newTab.reload();
            report(`${tag} after closing the old tab`, await recovered(browser));
          } finally {
            await browser.context.close();
          }
        });
      }

      test('storage is nearly full during the upgrade', async () => {
        const browser = await installed('quota');
        try {
          const page = await browser.context.newPage();
          await page.goto('about:blank');
          const session = await browser.context.newCDPSession(page);
          await session.send('Storage.overrideQuotaForOrigin', {
            origin: new URL(server.url).origin,
            quotaSize: 1_000_000,
          });
          await openInstalledApplication(page, `${server.url}#recordings`);
          await page.waitForTimeout(3_000);
          report(`${tag} full: store version`, String(await storeVersion(page)));
          report(`${tag} full: page`, (await shown(page)).slice(0, 700));
          await session.send('Storage.overrideQuotaForOrigin', {
            origin: new URL(server.url).origin,
          });
          await page.close();
          report(`${tag} after space is free`, await recovered(browser));
        } finally {
          await browser.context.close();
        }
      });
    }

    test('going back to the old version and forward again', async () => {
      await server.deploy(old);
      const browser = await openBrowser(copyProfile(seeded, 'back'), executablePath);
      try {
        const first = await browser.context.newPage();
        await openInstalledApplication(first, server.url);
        const page = await update(browser.context, first, server, current);
        await expect.poll(() => storeVersion(page), { timeout: 20_000 }).toBe(CURRENT_STORE);
        upgraded = await snapshot(page);
        const back = await update(browser.context, page, server, old);
        for (const hash of [...MAIN_PAGES, 'recordings/5e551000-0000-4000-8000-000000000003']) {
          await go(back, hash);
          await back.waitForTimeout(1_000);
          report(`${tag} back, #${hash}`, (await shown(back)).slice(0, 900));
        }
        report(`${tag} back: problems`, [...new Set(browser.problems)]);
        const forward = await update(browser.context, back, server, current);
        await go(forward, 'recordings');
        await expect(libraryRows(forward).first()).toBeVisible({ timeout: 20_000 });
        const lines = compare(upgraded, await snapshot(forward));
        report(`${tag} back and forward again`, lines);
        expect(lines.filter((line) => /LOST|files:.*changed/.test(line))).toEqual([]);
      } finally {
        await browser.context.close();
      }
    });
  });
}
