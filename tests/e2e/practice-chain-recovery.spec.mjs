// A vowel-chain take recovered after a reload saves the vowel, chain and step it started on, even
// when the chain selection changed before Save, and the saved take it was pinned against when
// the pin matched that task. Chromium or Firefox supplies a fake microphone.
import { expect, test } from './fixtures.mjs';
import { fakeMicrophone } from './browsers.mjs';
import {
  assembleRelease,
  chooseFeminineReference,
  chooseTakeSetting,
  openTakeSettings,
  site,
  takeLogged,
} from './releases.mjs';
import { backupFile, confirmRestore, SPEECH_REPORT } from './seed.mjs';

test.use({ launchOptions: fakeMicrophone() });

let server;
test.beforeAll(async () => {
  server = await site(await assembleRelease({ pyodide: true }));
});
test.afterAll(async () => {
  await server?.close();
});

const PINNED = '5c1d2e3f-0000-4000-8000-000000000001';

// Every saved practice record's chain fields and pinned take, read from the browser store; the
// seeded pinned take is left out.
const savedChains = (page) =>
  page.evaluate(async (pinned) => {
    const done = (request) =>
      new Promise((resolve, reject) => {
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
      });
    const found = [];
    for (const { name } of await indexedDB.databases()) {
      const db = await done(indexedDB.open(name));
      try {
        if (!db.objectStoreNames.contains('settings')) continue;
        for (const row of await done(db.transaction('settings').objectStore('settings').getAll())) {
          const record = row?.chain_vowel !== undefined ? row : row?.value;
          if (record?.chain_vowel !== undefined && record.id && record.id !== pinned)
            found.push([
              record.chain_vowel,
              record.chain_index,
              record.chain_step,
              record.context?.snapshot_source_record_id,
            ]);
        }
      } finally {
        db.close();
      }
    }
    return found;
  }, PINNED);

// A computer lists its default input twice: as "default" and under its own id, in one group. Chromium's
// fake default is in a group of its own, so this puts the first listed input in that group.
const groupDefaultInput = (page) =>
  page.addInitScript(() => {
    const list = navigator.mediaDevices.enumerateDevices.bind(navigator.mediaDevices);
    navigator.mediaDevices.enumerateDevices = async () => {
      const devices = await list();
      const inputs = devices.filter((device) => device.kind === 'audioinput');
      const byDefault = inputs.find((device) => device.deviceId === 'default');
      const own = inputs.find((device) => device.deviceId !== 'default');
      if (byDefault && own) Object.defineProperty(own, 'groupId', { value: byDefault.groupId });
      return devices;
    };
  });

// The setup tag a take from the default input saves (web/app/microphone-access.ts): a digest of the
// browser's own salt, which this sets, and the input's id.
const defaultInputTag = (page) =>
  page.evaluate(async () => {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const { deviceId, groupId } = stream.getAudioTracks()[0].getSettings();
    stream.getTracks().forEach((track) => track.stop());
    const own = (await navigator.mediaDevices.enumerateDevices()).find(
      (device) =>
        device.kind === 'audioinput' && device.groupId === groupId && device.deviceId !== 'default'
    );
    localStorage.setItem('captureSetupSalt', 'salt');
    const id = deviceId === 'default' ? own.deviceId : deviceId;
    const bytes = new TextEncoder().encode(JSON.stringify(['salt', id]));
    const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
    return [...digest.slice(0, 16)].map((byte) => byte.toString(16).padStart(2, '0')).join('');
  });

// Restores one saved take of `vowel`, chain 2, step 4 with a live resonance reading and an analysis
// recorded on the microphone Practice uses, so Pin can use it.
async function seedPinnedTake(page, vowel) {
  const record = {
    id: PINNED,
    timestamp: '2026-10-01T10:00:00Z',
    duration_seconds: 10,
    percent_in_target: null,
    exercise: 'Resonance target',
    exercise_id: 'resonance-target',
    exercise_adherence: null,
    dispersion_estimator: 'live_lpc_f1_f3_v1',
    median_pitch_hz: 200,
    median_dispersion_hz: 1180,
    target_low: null,
    target_high: null,
    session_id: 'pinned-take',
    self_rating: null,
    feedback_mode: null,
    stage_kind: null,
    plan_id: null,
    chain_vowel: vowel,
    chain_index: 2,
    chain_step: 4,
  };
  await groupDefaultInput(page);
  await page.goto(`${server.url}#settings`);
  const result = structuredClone(SPEECH_REPORT);
  result.analysis.audio_info.setup_fingerprint = await defaultInputTag(page);
  const session = {
    id: 'pinned-take',
    record_id: PINNED,
    filename: 'pinned-take.wav',
    label: null,
    timestamp: record.timestamp,
    has_audio: true,
    result,
  };
  await page.getByLabel('Backup file').setInputFiles(
    backupFile([session], {
      audio: true,
      settings: [{ key: `practice-record:${PINNED}`, value: record }],
    })
  );
  await confirmRestore(page);
}

// The browser opens another input from now on and fires no event for it.
const openAnotherInput = (page) =>
  page.evaluate(() => {
    const { getSettings } = MediaStreamTrack.prototype;
    MediaStreamTrack.prototype.getSettings = function () {
      return { ...getSettings.call(this), deviceId: 'another-input' };
    };
  });

// `pin` names the snapshot control clicked before Start, if any; `beforeStart` runs just before it.
async function startChainTake(page, pin, beforeStart) {
  await page.goto(`${server.url}#practice`);
  await chooseFeminineReference(page);
  if (pin) await chooseTakeSetting(page, 'Show', 'Resonance');
  await page
    .getByRole('combobox', { name: 'Exercise', exact: true })
    .selectOption('resonance-target');
  await page.getByRole('combobox', { name: 'Vowel', exact: true }).selectOption('oo');
  await page.getByRole('button', { name: 'Chain 2', exact: true }).click();
  for (let i = 0; i < 3; i++)
    await page.getByRole('button', { name: 'More complex', exact: true }).click();
  await expect(page.getByText('oo, chain 2, step 4 of 5', { exact: true })).toBeVisible();
  // The snapshot's Pin controls are Take settings' Your mark.
  if (pin) {
    const sheet = await openTakeSettings(page);
    await sheet.getByRole('button', { name: pin, exact: true }).click();
    await sheet.getByRole('button', { name: 'Close', exact: true }).click();
  }
  const start = page.getByRole('button', { name: 'Start', exact: true });
  await expect(start).toBeEnabled();
  await beforeStart?.(page);
  await start.click();
  await expect(page.getByRole('button', { name: 'Stop', exact: true })).toBeVisible();
  await expect(page.getByRole('combobox', { name: 'Vowel', exact: true })).toBeDisabled();
  await takeLogged(page);
}

// After the reload the selection moves to ee, chain 1, step 2 before the recovered take is saved.
async function changeSelectionAndSave(page) {
  await page.goto(`${server.url}#practice`);
  await chooseFeminineReference(page);
  await page
    .getByRole('combobox', { name: 'Exercise', exact: true })
    .selectOption('resonance-target');
  await page.getByRole('combobox', { name: 'Vowel', exact: true }).selectOption('ee');
  await page.getByRole('button', { name: 'More complex', exact: true }).click();
  await expect(page.getByText('ee, chain 1, step 2 of 5', { exact: true })).toBeVisible();
  const offer = page.getByRole('region', { name: 'Unsaved recordings' });
  await offer.getByRole('button', { name: 'Save and analyze' }).click();
  const saved = offer.getByText('The take was saved', { exact: true });
  await expect(saved).toBeVisible();
}

test('a reload during capture recovers one record with the chain it started on', async ({
  page,
  browserName,
}) => {
  test.skip(
    browserName === 'webkit',
    'Playwright WebKit cannot open the application store and package cache together'
  );
  await startChainTake(page);
  await page.reload();
  await changeSelectionAndSave(page);
  await expect.poll(() => savedChains(page)).toEqual([['oo', 2, 4, null]]);
});

test('a reload after Stop and before Save recovers one record with the chain it started on', async ({
  page,
  browserName,
}) => {
  test.skip(
    browserName === 'webkit',
    'Playwright WebKit cannot open the application store and package cache together'
  );
  await startChainTake(page);
  await page.getByRole('button', { name: 'Stop', exact: true }).click();
  await expect(page.getByRole('region', { name: 'Take recap' })).toBeVisible();
  // The recap replaces the gauges and their step prompt; the locked setup still shows the take's chain.
  await expect(page.getByRole('combobox', { name: 'Vowel', exact: true })).toHaveValue('oo');
  await expect(page.getByRole('button', { name: 'Chain 2', exact: true })).toHaveAttribute(
    'aria-pressed',
    'true'
  );
  await expect(page.getByRole('button', { name: 'Chain 2', exact: true })).toBeDisabled();
  await page.reload();
  await changeSelectionAndSave(page);
  await expect.poll(() => savedChains(page)).toEqual([['oo', 2, 4, null]]);
});

for (const [pin, vowel, saved, beforeStart] of [
  ['Pin matching take', 'oo', PINNED],
  ['Pin matching take', 'oo', null, openAnotherInput],
  ['Pin another take (exploration)', 'ee', null],
]) {
  test(`a take recovered after a reload during capture saves ${saved ? 'the pinned take' : 'no pinned take'} after ${pin}${beforeStart ? ' when Start opens another input' : ''}`, async ({
    page,
    browserName,
  }) => {
    test.skip(
      browserName === 'webkit',
      'Playwright WebKit cannot open the application store and package cache together'
    );
    await seedPinnedTake(page, vowel);
    await startChainTake(page, pin, beforeStart);
    // The role leaves out what screen readers cannot reach, such as the gauge's label.
    await expect(
      page
        .getByRole('paragraph')
        .filter({ hasText: /^Your mark was made with a different microphone/ })
    ).toHaveCount(beforeStart ? 1 : 0);
    await page.reload();
    await changeSelectionAndSave(page);
    await expect.poll(() => savedChains(page)).toEqual([['oo', 2, 4, saved]]);
  });
}

test("switching chain, stair, chant and carryover shows only the chosen task's chain text", async ({
  page,
  browserName,
}) => {
  test.skip(
    browserName === 'webkit',
    'Playwright WebKit cannot open the application store and package cache together'
  );
  await page.goto(`${server.url}#practice`);
  await chooseFeminineReference(page);
  const exercise = page.getByRole('combobox', { name: 'Exercise', exact: true });
  const prompt = page.locator('#practice-view [data-block="chain_prompt"]');
  await exercise.selectOption('resonance-target');
  await page.getByRole('combobox', { name: 'Vowel', exact: true }).selectOption('oo');
  await expect(prompt).toContainText('moon');
  for (const id of ['pitch-stair', 'chant', 'carryover-prompt']) {
    await exercise.selectOption(id);
    await expect(prompt).toBeHidden();
    await expect(exercise).toHaveValue(id);
  }
  await exercise.selectOption('resonance-target');
  await expect(prompt).toContainText('oo, chain 1, step 1 of 5');
});
