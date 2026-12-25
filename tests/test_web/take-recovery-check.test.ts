// A startup check for unsaved takes that fails says so on the page and can be tried again.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import { IDBFactory } from 'fake-indexeddb';
import '../web_golden/worker-url.mjs';
import type { DeviceOperations } from '../../web/app/application/device';
import type { TakeRecovery } from '../../web/app/application/take-recovery';
import { context, storage } from './take-context-fixture';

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

const settings = { sampleRate: 8000, maxSamples: 80000, settings: {}, label: null };
const region = () => document.querySelector<HTMLElement>('[aria-label="Unsaved recordings"]');
const buttons = () => [...(region()?.querySelectorAll('button') ?? [])];
const text = () => region()?.textContent ?? '';
async function until(condition: () => boolean, what: string) {
  for (let i = 0; i < 300 && !condition(); i += 1) await new Promise((r) => setTimeout(r, 5));
  assert.ok(condition(), what);
}

test('a failed check is shown, stays while it fails again, and gives way to the takes it finds', async (t) => {
  const { installApplication, installDevice } = await import('../../web/app/application/bootstrap');
  const { practiceTakeLog } = await import('../../web/app/practice-take-log');
  const { app } = await storage(t);
  // The log also holds a take whose record was deleted; a check that succeeds clears it.
  const deleted = context();
  // Another tab saves a take while the last check reads the practice records, so its job is not held then.
  let savedMeanwhile = false;
  installApplication({
    ...app,
    listPracticeRecords: async () => {
      savedMeanwhile = true;
      return { items: [], deleted_ids: [deleted.record_id] };
    },
  });
  const log = await practiceTakeLog();
  // This one's log goes while the last check reads the held jobs: another tab is saving it.
  const elsewhere = { ...context(), record_id: '5c1d2e3f-0000-4000-8000-0000000000ed' };
  for (const take of [deleted, elsewhere]) await (await log.open(take, settings, () => {})).close();
  const checks: Array<() => ReturnType<DeviceOperations['heldTakes']>> = [
    () => Promise.reject(new Error('storage is busy')),
    () => Promise.reject(new Error('storage is still busy')),
    async () => {
      const held = { startedAt: null, label: null, durationSeconds: 4 };
      await log.remove(elsewhere.record_id);
      return [
        { ...held, id: 'held', recordId: null },
        ...(savedMeanwhile ? [] : [{ ...held, id: 'saved-too', recordId: null }]),
        { ...held, id: 'saved', recordId: elsewhere.record_id },
      ];
    },
  ];
  installDevice({
    heldTakes: () => checks.shift()!(),
  } as Partial<DeviceOperations> as DeviceOperations);
  t.mock.method(console, 'error', () => {});

  await import('../../web/app/take-recovery');
  await until(() => region() !== null, 'the page says that the check failed');
  assert.match(text(), /Couldn't check for unsaved recordings/);
  assert.match(text(), /Nothing was deleted\./);
  assert.equal((await log.list(true)).length, 2);
  assert.deepEqual(
    buttons().map((button) => button.textContent),
    ['Try again']
  );
  assert.equal(document.querySelector('body > header')!.nextElementSibling, region());

  buttons()[0].click();
  assert.equal(buttons()[0].getAttribute('aria-disabled'), 'true');
  await until(() => /failed again/.test(text()), 'a second failure is said');
  // Some failures last until the page loads again, so the text says to reload and gives the reason.
  assert.match(text(), /Reload the page to check once more\. storage is still busy/);
  assert.equal(buttons()[0].getAttribute('aria-disabled'), null);

  buttons()[0].click();
  // Empty while it runs, so that a screen reader says the same failure again.
  assert.doesNotMatch(text(), /failed again/);
  await until(() => /was stopped but not saved/.test(text()), 'the take is offered');
  assert.doesNotMatch(text(), /Couldn't check/);
  assert.equal(text().match(/was stopped but not saved/g)!.length, 1);
  assert.equal((await log.list(true)).length, 0);
  assert.equal(document.querySelectorAll('[aria-label="Unsaved recordings"]').length, 1);
  assert.ok(region()!.contains(document.activeElement), 'focus stays with the notice');
});

test('a retry that finds nothing says so', async (t) => {
  region()?.remove();
  t.mock.method(console, 'error', () => {});
  const { offerRecovery } = await import('../../web/app/take-recovery-check');
  let failed = false;
  await offerRecovery(async () => {
    if (failed) return null;
    failed = true;
    throw new Error('storage is busy');
  });
  buttons()[0].focus();
  buttons()[0].click();
  await until(() => /No unsaved recordings were found/.test(text()), 'the empty result is said');
  assert.ok(region()!.contains(document.activeElement), 'focus stays with the notice');
  assert.deepEqual(
    buttons().map((button) => button.textContent),
    ['Got it']
  );
  buttons()[0].click();
  assert.equal(region(), null);
});

test('a check that ends after the user has moved on leaves the focus where it is', async (t) => {
  region()?.remove();
  t.mock.method(console, 'error', () => {});
  const { offerRecovery } = await import('../../web/app/take-recovery-check');
  const checks: Array<(found: null) => void> = [];
  let failed = false;
  await offerRecovery(() => {
    if (failed) return new Promise((resolve) => checks.push(resolve));
    failed = true;
    return Promise.reject(new Error('storage is busy'));
  });
  buttons()[0].focus();
  buttons()[0].click();
  const field = document.body.appendChild(document.createElement('input'));
  t.after(() => field.remove());
  field.focus();
  checks[0](null);
  await until(() => /No unsaved recordings were found/.test(text()), 'the empty result is said');
  assert.equal(document.activeElement, field);
});

test('the notice opens inside an open sheet, and the takes a retry finds stay on the page after it closes', async (t) => {
  region()?.remove();
  t.mock.method(console, 'error', () => {});
  const { offerRecovery } = await import('../../web/app/take-recovery-check');
  const { openSheet } = await import('../../web/app/components/sheet');
  const { el } = await import('../../web/app/shared/dom-helpers');
  const { interruptedTake, renderTakeRecovery } = await import('../../web/app/take-recovery');
  const take = { id: 'a', startedAt: null, durationSeconds: 3, label: null };
  const offered = interruptedTake({ ...take, savable: true, deleted: false }, {} as TakeRecovery);
  const sheet = openSheet({ label: 'Take settings', content: [el('button')], opener: null });
  let failed = false;
  await offerRecovery(async () => {
    if (failed) return renderTakeRecovery([offered]);
    failed = true;
    throw new Error('storage is busy');
  });
  const dialog = document.querySelector('dialog')!;
  assert.ok(dialog.contains(region()), 'the notice can be reached while the sheet is open');
  buttons()[0].click();
  await until(() => /was recorded but not saved/.test(text()), 'the take is offered');
  assert.ok(dialog.contains(region()));
  sheet.close();
  assert.equal(document.querySelector('body > header')!.nextElementSibling, region());
});

test('Got it inside an open sheet leaves the focus in the sheet', async (t) => {
  region()?.remove();
  t.mock.method(console, 'error', () => {});
  const { offerRecovery } = await import('../../web/app/take-recovery-check');
  const { openSheet } = await import('../../web/app/components/sheet');
  const { el } = await import('../../web/app/shared/dom-helpers');
  const inside = el('button');
  const sheet = openSheet({
    label: 'Take settings',
    content: [inside],
    opener: null,
    initialFocus: inside,
  });
  t.after(() => sheet.close());
  let failed = false;
  await offerRecovery(async () => {
    if (failed) return null;
    failed = true;
    throw new Error('storage is busy');
  });
  buttons()[0].focus();
  buttons()[0].click();
  await until(() => /No unsaved recordings were found/.test(text()), 'the empty result is said');
  buttons()[0].focus();
  buttons()[0].click();
  assert.equal(region(), null);
  assert.equal(document.activeElement, inside);
});

for (const [outcome, end, said] of [
  ['finds nothing', 'resolve', /No unsaved recordings were found/],
  ['fails again', 'reject', /The check failed again/],
] as const) {
  test(`a retry that ${outcome} says so inside a sheet opened while it ran`, async (t) => {
    region()?.remove();
    t.mock.method(console, 'error', () => {});
    const { offerRecovery } = await import('../../web/app/take-recovery-check');
    const { openSheet } = await import('../../web/app/components/sheet');
    const { el } = await import('../../web/app/shared/dom-helpers');
    let finish: () => void = () => assert.fail('No retry is running');
    let failed = false;
    await offerRecovery(() => {
      if (failed)
        return new Promise((resolve, reject) => {
          finish = () =>
            end === 'resolve' ? resolve(null) : reject(new Error('storage is still busy'));
        });
      failed = true;
      return Promise.reject(new Error('storage is busy'));
    });
    buttons()[0].click();
    const inside = el('button');
    const sheet = openSheet({ label: 'Take settings', content: [inside], opener: null });
    inside.focus();
    finish();
    await until(() => said.test(text()), 'the outcome is said');
    assert.ok(document.querySelector('dialog')!.contains(region()));
    assert.equal(document.activeElement, inside);
    sheet.close();
    assert.equal(document.querySelector('body > header')!.nextElementSibling, region());
  });
}

test('a deleted take that stays in the log is not offered and does not hide the others', async (t) => {
  const warn = t.mock.method(console, 'warn', () => {});
  const { createTakeRecovery } = await import('../../web/app/application/take-recovery');
  const { openTakeLog } = await import('../../web/app/storage/takes');
  const { app } = await storage(t);
  const log = await openTakeLog({ indexedDB: new IDBFactory(), locks: null });
  t.after(() => log.close());
  const kept = context();
  const deleted = { ...context(), record_id: '5c1d2e3f-0000-4000-8000-0000000000de' };
  for (const take of [deleted, kept]) await (await log.open(take, settings, () => {})).close();
  log.forget = () => Promise.reject(new Error('storage is busy'));
  const recovery = createTakeRecovery(log, async () => assert.fail('Unexpected save'), {
    ...app,
    listPracticeRecords: async () => ({ items: [], deleted_ids: [deleted.record_id] }),
  });
  assert.deepEqual(
    (await recovery.list()).map((take) => take.id),
    [kept.record_id]
  );
  assert.equal(warn.mock.callCount(), 1);
});
