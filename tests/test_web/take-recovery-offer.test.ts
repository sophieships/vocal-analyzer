import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import { IDBFactory } from 'fake-indexeddb';
import '../web_golden/worker-url.mjs';
import { createDeviceOperations, type RuntimeRelease } from '../../web/app/application/device';
import { recordingFile } from '../../web/app/application/wav';
import type { DeviceOperations } from '../../web/app/application/device';
import type { PackageInstaller } from '../../web/app/packages/installer';
import type { BrowserSpeakerInference } from '../../web/app/inference/speaker';
import type { TakeRecovery } from '../../web/app/application/take-recovery';
import { context, storage } from './take-context-fixture';

const recovery: Partial<TakeRecovery> = {
  save: async () => assert.fail('Unexpected recovery save'),
};

const requireGolden = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'));
const { JSDOM } = requireGolden('jsdom');
const { window } = new JSDOM('<body><header></header></body>', { url: 'https://app.test/' });
requireGolden('./dialog-stub.cjs')(window);
Object.assign(globalThis, {
  window,
  document: window.document,
  HTMLElement: window.HTMLElement,
  indexedDB: new IDBFactory(),
});

async function until(condition: () => boolean, what: string) {
  for (let i = 0; i < 200 && !condition(); i += 1) await new Promise((r) => setTimeout(r, 1));
  assert.ok(condition(), what);
}

test('an interrupted Practice take whose log never got its job id and an interrupted recording give exactly two offers', async (t) => {
  const { installApplication, installDevice } = await import('../../web/app/application/bootstrap');
  const { practiceTakeLog } = await import('../../web/app/practice-take-log');
  const { TakeLog } = await import('../../web/app/storage/takes');
  const { store, app } = await storage(t);
  installApplication(app);
  installDevice(
    createDeviceOperations({
      store,
      packages: {} as PackageInstaller,
      release: {} as RuntimeRelease,
      watchRuntimeDownload: () => () => {},
      downloadRuntime: async () => {},
      speaker: {} as BrowserSpeakerInference,
      locks: null,
      now: () => Date.now() + 11 * 60_000,
    })
  );
  // Practice logs the take, the worker holds its recording under the take's record id, and the
  // tab closes before the log learns the job id.
  const take = context();
  const log = await practiceTakeLog();
  const writer = await log.open(
    take,
    { sampleRate: 8000, maxSamples: 800_000, settings: {}, label: 'Practice — Pitch glide' },
    () => {}
  );
  writer.append(new ArrayBuffer(3 * 8000 * 2));
  await app.finalizeRecording(
    recordingFile([new ArrayBuffer(3 * 8000 * 2)], 3 * 8000, 8000, 'realtime-session.wav'),
    {},
    'hold',
    'Practice — Pitch glide',
    take.record_id
  );
  await writer.close();
  // A browser-release recording in the same log, whose tab closed while it recorded.
  assert.ok(log instanceof TakeLog);
  const recording = log.begin(
    { sampleRate: 8000, maxSamples: 800_000, settings: {}, label: null },
    () => {}
  );
  recording.append(new ArrayBuffer(2 * 8000 * 2));
  await recording.close();

  await import('../../web/app/take-recovery');
  for (let i = 0; i < 200 && !document.querySelector('[aria-label="Unsaved recordings"]'); i += 1)
    await new Promise((r) => setTimeout(r, 10));
  const region = document.querySelector('[aria-label="Unsaved recordings"]');
  assert.ok(region, 'the unsaved take is offered');
  const rows = [...region.firstElementChild!.children].map(
    (row) => row.querySelector('p')!.textContent!
  );
  assert.equal(rows.length, 2);
  assert.match(
    rows[0],
    /^A live take \(Practice — Pitch glide\) from .+, 0:03 long, was recorded but not saved\.$/
  );
  assert.match(rows[1], /^A live take from .+, 0:02 long, was recorded but not saved\.$/);
});

test('a take whose record was deleted is offered for Download and Discard only', async () => {
  const { interruptedTake, renderTakeRecovery } = await import('../../web/app/take-recovery');
  const take = interruptedTake(
    { id: 'gone', startedAt: null, durationSeconds: 3, label: null, savable: true, deleted: true },
    recovery as TakeRecovery
  );
  assert.equal(take.save, null);
  assert.equal(
    take.description,
    "A live take, 0:03 long, was found. This take's record was deleted, so it can't be saved again."
  );
  const region = renderTakeRecovery([take])!;
  assert.deepEqual(
    [...region.querySelectorAll('button')].map((button) => button.textContent),
    ['Download', 'Discard']
  );
});

test('a Save refused because the record was deleted leaves Download and Discard', async () => {
  const { ApplicationError } = await import('../../web/app/application/contracts');
  const { installDevice } = await import('../../web/app/application/bootstrap');
  const { renderTakeRecovery } = await import('../../web/app/take-recovery');
  // The analyzer is downloaded, so Save asks nothing.
  const operations = {
    runtimeDownloadSize: async () => 0,
  } satisfies Pick<DeviceOperations, 'runtimeDownloadSize'>;
  installDevice(operations as DeviceOperations);
  const region = renderTakeRecovery([
    {
      description: 'A live take was recorded but not saved.',
      save: async () => {
        throw new ApplicationError('practice_record_deleted', 'deleted', 409);
      },
      download: async () => {
        throw new Error('unused');
      },
      discard: async () => {},
    },
  ])!;
  [...region.querySelectorAll('button')]
    .find((button) => button.textContent === 'Save and analyze')!
    .click();
  for (let i = 0; i < 100 && region.querySelectorAll('button').length === 3; i += 1)
    await new Promise((r) => setTimeout(r, 1));
  assert.deepEqual(
    [...region.querySelectorAll('button')].map((button) => button.textContent),
    ['Download', 'Discard']
  );
});

// Saving analyzes the take, so on a device without the analyzer Save and analyze asks first
// (SYSTEM-STATES.md "Take recovery").
test('Save and analyze asks for the analyzer: Not now saves nothing, agreeing saves once it is downloaded', async () => {
  const { installDevice } = await import('../../web/app/application/bootstrap');
  const { renderTakeRecovery } = await import('../../web/app/take-recovery');
  let installed = false;
  const downloads: (() => void)[] = [];
  const operations: Partial<DeviceOperations> = {
    runtimeDownloadSize: async () => (installed ? 0 : 16_000_000),
    runtimeInstalled: async () => installed,
    earlierRuntimeStored: async () => false,
    watchRuntimeDownload: () => () => {},
    downloadRuntime: () =>
      new Promise<void>((done) => {
        downloads.push(() => {
          installed = true;
          done();
        });
      }),
  };
  installDevice(operations as DeviceOperations);
  let saves = 0;
  const region = renderTakeRecovery([
    {
      description: 'A live take was recorded but not saved.',
      save: async () => {
        saves += 1;
      },
      download: async () => {
        throw new Error('unused');
      },
      discard: async () => {},
    },
  ])!;
  document.body.replaceChildren(region);
  const save = () =>
    [...region.querySelectorAll('button')].find(
      (button) => button.textContent === 'Save and analyze'
    )!;
  const sheet = () => document.querySelector('.va-consent');
  const consent = (label: string) =>
    [...sheet()!.querySelectorAll('button')].find((button) => button.textContent === label)!;

  save().focus();
  save().click();
  await until(() => sheet() !== null, 'Save asks first');
  assert.equal(
    sheet()!.querySelector('.va-sheet__title')!.textContent,
    'Download the analyzer to this browser?'
  );
  consent('Not now').click();
  await until(() => save().getAttribute('aria-disabled') !== 'true', 'Not now gives the row back');
  assert.deepEqual(
    { sheet: sheet() !== null, saves, focused: document.activeElement === save() },
    { sheet: false, saves: 0, focused: true }
  );

  save().click();
  await until(() => sheet() !== null, 'the next Save asks again');
  consent('Download and continue').click();
  await until(() => downloads.length === 1, 'agreeing starts the download');
  assert.equal(saves, 0);
  save().click();
  assert.equal(sheet(), null);
  assert.equal(downloads.length, 1);
  downloads[0]();
  await until(() => /The take was saved/.test(region.textContent!), 'the row confirms the save');
  assert.equal(saves, 1);
});

test('a take started at 00:29 local time reads "12:29 am", as the recording rows write the time', async () => {
  const { interruptedTake } = await import('../../web/app/take-recovery');
  const startedAt = new Date(new Date().getFullYear(), 9, 11, 0, 29).toISOString();
  const take = interruptedTake(
    { id: 'late', startedAt, durationSeconds: 3, label: null, savable: true, deleted: false },
    recovery as TakeRecovery
  );
  assert.equal(
    take.description,
    'A live take from Oct 11, 12:29 am, 0:03 long, was recorded but not saved.'
  );
});

// SYSTEM-STATES.md "Take recovery": Discard and Remove from this browser act at once with the undo
// bar and ask nothing first; the take is deleted only when the bar ends or the page goes away.
async function offerWithUndo(downloadFirst: boolean) {
  const { renderTakeRecovery } = await import('../../web/app/take-recovery');
  const discards: string[] = [];
  const region = renderTakeRecovery([
    {
      description: 'A live take was recorded but not saved.',
      save: null,
      download: async () => ({ url: 'blob:take', release() {}, filename: 'unsaved-take.wav' }),
      discard: async () => {
        discards.push('discard');
      },
    },
  ])!;
  document.body.appendChild(region);
  // jsdom cannot follow the download link.
  document.addEventListener(
    'click',
    (event) => {
      if ((event.target as HTMLElement).tagName === 'A') event.preventDefault();
    },
    true
  );
  const buttonNamed = (label: string) =>
    [...region.querySelectorAll('button')].find((button) => button.textContent === label)!;
  if (downloadFirst) {
    buttonNamed('Download').click();
    for (let i = 0; i < 100 && !buttonNamed('Remove from this browser'); i += 1)
      await new Promise((r) => setTimeout(r, 1));
  }
  const bar = () => document.querySelector<HTMLElement>('.va-undo');
  const shown = () => ({
    sheet: !!document.querySelector('.va-confirm'),
    bar: bar() && !bar()!.hidden ? bar()!.querySelector('.va-undo__text')!.textContent : null,
    offerShown:
      region.isConnected &&
      !region.hidden &&
      !(region.querySelector('.va-notice') as HTMLElement).hidden,
    discards: [...discards],
  });
  return { region, buttonNamed, bar, shown, discards };
}

for (const [label, downloadFirst, message] of [
  ['Discard', false, 'Discarded the take'],
  ['Remove from this browser', true, 'Removed the take from this browser'],
] as const) {
  test(`${label} shows the undo bar with no sheet, Undo brings the offer back, and the take goes once the bar ends`, async () => {
    const offer = await offerWithUndo(downloadFirst);
    offer.buttonNamed(label).click();
    await new Promise((r) => setTimeout(r, 0));
    assert.deepEqual(offer.shown(), {
      sheet: false,
      bar: message,
      offerShown: false,
      discards: [],
    });
    [...offer.bar()!.querySelectorAll('button')]
      .find((button) => button.textContent === 'Undo')!
      .click();
    await new Promise((r) => setTimeout(r, 0));
    assert.deepEqual(offer.shown(), { sheet: false, bar: null, offerShown: true, discards: [] });
    offer.buttonNamed(label).click();
    window.dispatchEvent(new window.Event('pagehide'));
    for (let i = 0; i < 100 && offer.region.isConnected; i += 1)
      await new Promise((r) => setTimeout(r, 1));
    assert.deepEqual(offer.shown(), {
      sheet: false,
      bar: null,
      offerShown: false,
      discards: ['discard'],
    });
    assert.equal(offer.region.isConnected, false);
  });
}
