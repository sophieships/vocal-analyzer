// A vowel-chain take recovered after a reload saves the vowel, chain and step it started on, even
// when the chain selection changed before Save (#925). The release's fixture runtime has the
// stand-in Pyodide loader (release-fixture.mjs) and Chromium or Firefox supplies a fake microphone.
import { expect, test } from './fixtures.mjs';
import { fakeMicrophone } from './browsers.mjs';
import { agreeToRuntimeDownload, assembleRelease, chooseFeminineReference, loggedTakeSeconds, site } from './releases.mjs';

test.use({ launchOptions: fakeMicrophone() });

let server;
test.beforeAll(async () => { server = await site(await assembleRelease({ pyodide: true })); });
test.afterAll(async () => { await server?.close(); });

// Every saved practice record's chain fields, read from the browser store.
const savedChains = page => page.evaluate(async () => {
  const done = request => new Promise((resolve, reject) => { request.onsuccess = () => resolve(request.result); request.onerror = () => reject(request.error); });
  const found = [];
  for (const { name } of await indexedDB.databases()) {
    const db = await done(indexedDB.open(name));
    try {
      if (!db.objectStoreNames.contains('settings')) continue;
      for (const row of await done(db.transaction('settings').objectStore('settings').getAll())) {
        const record = row?.chain_vowel !== undefined ? row : row?.value;
        if (record?.chain_vowel !== undefined && record.id) found.push([record.chain_vowel, record.chain_index, record.chain_step]);
      }
    } finally { db.close(); }
  }
  return found;
});

async function startChainTake(page) {
  await page.goto(`${server.url}#practice`);
  await chooseFeminineReference(page);
  await page.getByRole('combobox', { name: 'Exercise', exact: true }).selectOption('resonance-target');
  await page.getByRole('button', { name: 'oo too', exact: true }).click();
  await page.getByRole('button', { name: 'Chain 2', exact: true }).click();
  for (let i = 0; i < 3; i++) await page.getByRole('button', { name: 'More complex', exact: true }).click();
  await expect(page.getByText('oo · chain 2 · step 4 of 5', { exact: true })).toBeVisible();
  const start = page.getByRole('button', { name: 'Start', exact: true });
  await expect(start).toBeEnabled();
  await start.click();
  await agreeToRuntimeDownload(page, 'start', page.getByRole('button', { name: 'Stop', exact: true }));
  await expect(page.getByText('Listening…')).toBeVisible();
  await expect(page.getByRole('button', { name: 'ee see', exact: true })).toBeDisabled();
  await expect.poll(() => loggedTakeSeconds(page)).toBeGreaterThanOrEqual(2);
}

// After the reload the selection moves to ee, chain 1, step 2 before the recovered take is saved.
async function changeSelectionAndSave(page) {
  await page.goto(`${server.url}#practice`);
  await chooseFeminineReference(page);
  await page.getByRole('combobox', { name: 'Exercise', exact: true }).selectOption('resonance-target');
  await page.getByRole('button', { name: 'ee see', exact: true }).click();
  await page.getByRole('button', { name: 'More complex', exact: true }).click();
  await expect(page.getByText('ee · chain 1 · step 2 of 5', { exact: true })).toBeVisible();
  const offer = page.getByRole('region', { name: 'Unsaved recordings' });
  await offer.getByRole('button', { name: 'Save and analyze' }).click();
  await expect(offer).toContainText('The take was saved');
}

test('a reload during capture recovers one record with the chain it started on', async ({ page, browserName }) => {
  test.skip(browserName === 'webkit', 'Playwright WebKit cannot open the application store and package cache together');
  await startChainTake(page);
  await page.reload();
  await changeSelectionAndSave(page);
  await expect.poll(() => savedChains(page)).toEqual([['oo', 2, 4]]);
});

test('a reload after Stop and before Save recovers one record with the chain it started on', async ({ page, browserName }) => {
  test.skip(browserName === 'webkit', 'Playwright WebKit cannot open the application store and package cache together');
  await startChainTake(page);
  await page.getByRole('button', { name: 'Stop', exact: true }).click();
  await expect(page.getByText('Take recap')).toBeVisible();
  // The recap replaces the gauges and their step prompt; the locked setup still shows the take's chain.
  await expect(page.getByRole('button', { name: 'oo too', exact: true })).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByRole('button', { name: 'Chain 2', exact: true })).toBeDisabled();
  await page.reload();
  await changeSelectionAndSave(page);
  await expect.poll(() => savedChains(page)).toEqual([['oo', 2, 4]]);
});

test('switching chain, stair, phrase, chant and carryover shows only the chosen task\'s chain text', async ({ page, browserName }) => {
  test.skip(browserName === 'webkit', 'Playwright WebKit cannot open the application store and package cache together');
  await page.goto(`${server.url}#practice`);
  await chooseFeminineReference(page);
  const exercise = page.getByRole('combobox', { name: 'Exercise', exact: true });
  const prompt = page.locator('#practice-view [data-block="chain_prompt"]');
  await exercise.selectOption('resonance-target');
  await page.getByRole('button', { name: 'oo too', exact: true }).click();
  await expect(prompt).toContainText('moon');
  for (const id of ['pitch-stair', 'phrase-read', 'chant', 'carryover-prompt']) {
    await exercise.selectOption(id);
    await expect(prompt).toBeHidden();
    await expect(exercise).toHaveValue(id);
  }
  await exercise.selectOption('resonance-target');
  await expect(prompt).toContainText('oo · chain 1 · step 1 of 5');
});
