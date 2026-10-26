import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import '../web_golden/worker-url.mjs';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))('jsdom');
// The module builds its page-wide bar when it loads, so a page exists first.
const shell = new JSDOM('<body></body>', { url: 'http://localhost/#home' });
Object.assign(globalThis, { window: shell.window, document: shell.window.document });
const modules = async () => ({
  ...await import('../../web/app/pending-deletes'),
  ...await import('../../web/app/application/http'),
});
type DeferredDelete = Parameters<ReturnType<typeof import('../../web/app/pending-deletes').createPendingDeletes>['defer']>[0];

// A clock the test advances by hand; nothing runs until it does.
function fakeClock() {
  let now = 0;
  let next = 0;
  const timers = new Map<number, { at: number; fn: () => void }>();
  return {
    setTimeout(fn: () => void, ms: number) { next += 1; timers.set(next, { at: now + ms, fn }); return next; },
    clearTimeout(handle: unknown) { timers.delete(handle as number); },
    async advance(ms: number) {
      now += ms;
      for (const [handle, timer] of [...timers]) {
        if (timer.at > now) continue;
        timers.delete(handle);
        timer.fn();
      }
      for (let i = 0; i < 5; i += 1) await new Promise(r => setImmediate(r));
    },
  };
}

async function page(options: { offline?: boolean; confirm?: boolean } = {}) {
  const { createPendingDeletes } = await modules();
  const dom = new JSDOM('<body><ul><li><button id="r1">r1</button></li><li><button id="r2">r2</button></li></ul></body>', { url: 'http://localhost/#home' });
  const clock = fakeClock();
  const confirms: string[] = [];
  const pending = createPendingDeletes({
    window: dom.window,
    document: dom.window.document,
    delayMs: 8000,
    setTimeout: clock.setTimeout,
    clearTimeout: clock.clearTimeout,
    offline: () => options.offline === true,
    confirm: message => { confirms.push(message); return options.confirm === true; },
  });
  const bar = () => dom.window.document.querySelector('.undo-bar') as HTMLElement;
  return { dom, doc: dom.window.document as Document, clock, pending, bar, confirms };
}

// A delete that records what happened to it.
function item(id: string, events: string[], overrides: Partial<DeferredDelete> = {}): DeferredDelete {
  return {
    keys: ['session:' + id],
    kind: 'recording',
    label: id + '.wav',
    hide: () => { events.push('hide ' + id); },
    commit: async () => { events.push('commit ' + id); },
    restore: () => { events.push('restore ' + id); },
    committed: () => { events.push('committed ' + id); },
    failed: (error) => { events.push('failed ' + id + ': ' + (error as Error).message); },
    ...overrides,
  };
}

test('a delete hides the row at once and is sent only after 8 s', async () => {
  const { clock, pending, bar } = await page();
  const events: string[] = [];
  pending.defer(item('s1', events));
  assert.deepEqual(events, ['hide s1']);
  assert.equal(bar().getAttribute('role'), 'status');
  assert.equal(bar().hidden, false);
  assert.equal(bar().textContent, 'Deleted “s1.wav”Undo');
  assert.equal(pending.isPending('session:s1'), true);

  await clock.advance(7999);
  assert.deepEqual(events, ['hide s1']);

  await clock.advance(1);
  assert.deepEqual(events, ['hide s1', 'commit s1', 'committed s1']);
  assert.equal(bar().hidden, true);
  assert.equal(pending.isPending('session:s1'), false);
});

test('Undo cancels the delete and restores the row', async () => {
  const { clock, pending, bar } = await page();
  const events: string[] = [];
  pending.defer(item('s1', events));
  await clock.advance(3000);
  (bar().querySelector('button') as HTMLButtonElement).click();
  await clock.advance(60000);
  assert.deepEqual(events, ['hide s1', 'restore s1']);
  assert.equal(bar().hidden, true);
  assert.equal(pending.isPending('session:s1'), false);
});

test('pagehide sends pending deletes at once', async () => {
  const { dom, clock, pending, bar } = await page();
  const events: string[] = [];
  pending.defer(item('s1', events));
  dom.window.dispatchEvent(new dom.window.Event('pagehide'));
  assert.deepEqual(events, ['hide s1', 'commit s1']);
  assert.equal(bar().hidden, true);
  await clock.advance(8000);
  assert.deepEqual(events, ['hide s1', 'commit s1', 'committed s1']);
});

test('the page going hidden sends pending deletes, and becoming visible does not', async () => {
  const { dom, doc, clock, pending } = await page();
  const events: string[] = [];
  let state = 'visible';
  Object.defineProperty(doc, 'visibilityState', { get: () => state });
  pending.defer(item('s1', events));
  doc.dispatchEvent(new dom.window.Event('visibilitychange'));
  assert.deepEqual(events, ['hide s1']);
  state = 'hidden';
  doc.dispatchEvent(new dom.window.Event('visibilitychange'));
  await clock.advance(0);
  assert.deepEqual(events, ['hide s1', 'commit s1', 'committed s1']);
});

test('deletes made while the bar is up share one bar, one timer and one Undo', async () => {
  const { clock, pending, bar } = await page();
  const events: string[] = [];
  pending.defer(item('s1', events));
  await clock.advance(5000);
  pending.defer(item('s2', events));
  pending.defer(item('s3', events));
  assert.equal(bar().querySelector('.undo-bar-text')!.textContent, 'Deleted 3 recordings');

  // The timer restarts with each delete, so s1 waits for the last one.
  await clock.advance(7999);
  assert.deepEqual(events, ['hide s1', 'hide s2', 'hide s3']);
  await clock.advance(1);
  assert.deepEqual(events, [
    'hide s1', 'hide s2', 'hide s3',
    'commit s1', 'committed s1', 'commit s2', 'committed s2', 'commit s3', 'committed s3',
  ]);
});

test('Undo on a batch restores every row in it', async () => {
  const { clock, pending, bar } = await page();
  const events: string[] = [];
  pending.defer(item('s1', events));
  pending.defer(item('p1', events, { kind: 'practice', keys: ['practice:p1', 'session:s9'] }));
  assert.equal(bar().querySelector('.undo-bar-text')!.textContent, 'Deleted 2 items');
  assert.equal(pending.isPending('session:s9'), true);
  (bar().querySelector('button') as HTMLButtonElement).click();
  await clock.advance(8000);
  assert.deepEqual(events, ['hide s1', 'hide p1', 'restore s1', 'restore p1']);
});

test('a batch commits in turn, and a failed item comes back with its error', async () => {
  const { clock, pending } = await page();
  const events: string[] = [];
  pending.defer(item('s1', events, { commit: async () => { events.push('commit s1'); throw new Error('500'); } }));
  pending.defer(item('s2', events));
  await clock.advance(8000);
  assert.deepEqual(events, [
    'hide s1', 'hide s2',
    'commit s1', 'restore s1', 'failed s1: 500', 'commit s2', 'committed s2',
  ]);
});

test('rows stay pending until their own delete has been sent', async () => {
  const { clock, pending } = await page();
  const events: string[] = [];
  let release!: () => void;
  pending.defer(item('s1', events, { commit: () => new Promise<void>(r => { release = r; }) }));
  pending.defer(item('s2', events));
  await clock.advance(8000);
  assert.equal(pending.isPending('session:s1'), true);
  assert.equal(pending.isPending('session:s2'), true);
  release();
  await clock.advance(0);
  assert.equal(pending.isPending('session:s1'), false);
  assert.equal(pending.isPending('session:s2'), false);
});

test('offline, a delete asks first and a declined confirm deletes nothing', async () => {
  const { clock, pending, bar, confirms } = await page({ offline: true, confirm: false });
  const events: string[] = [];
  assert.equal(pending.defer(item('s1', events)), false);
  await clock.advance(8000);
  assert.deepEqual(events, []);
  assert.deepEqual(confirms, ['You are offline, so this delete cannot be undone. Delete “s1.wav” now?']);
  assert.equal(bar().hidden, true);
});

test('offline, a confirmed delete is sent at once without an undo bar', async () => {
  const { clock, pending, bar } = await page({ offline: true, confirm: true });
  const events: string[] = [];
  assert.equal(pending.defer(item('s1', events)), true);
  await clock.advance(0);
  assert.deepEqual(events, ['hide s1', 'commit s1', 'committed s1']);
  assert.equal(bar().hidden, true);
});

test('focus moves to the next row after a delete, and to Undo when no row is left', async () => {
  const { doc, pending, bar } = await page();
  const rows = () => doc.querySelectorAll('li');
  pending.focusRowAt(rows(), 0);
  assert.equal(doc.activeElement!.id, 'r1');
  pending.focusRowAt(rows(), 5);
  assert.equal(doc.activeElement!.id, 'r2');
  pending.focusRowAt([], 0);
  assert.equal(doc.activeElement, bar().querySelector('button'));
});

test('when the bar closes with Undo focused, focus returns to where the delete left it', async () => {
  const { doc, clock, pending, bar } = await page();
  const events: string[] = [];
  pending.defer(item('s1', events, { hide: () => { (doc.getElementById('r2') as HTMLElement).focus(); } }));
  (bar().querySelector('button') as HTMLElement).focus();
  await clock.advance(8000);
  assert.equal(doc.activeElement!.id, 'r2');
});

test('the server build sends a flushed delete with keepalive', async () => {
  const { dom, pending } = await page();
  const { createHttpApplication } = await modules();
  const calls: Array<{ url: string; init: RequestInit | undefined }> = [];
  const http = createHttpApplication({
    fetch: async (input, init) => { calls.push({ url: String(input), init }); return new Response(null, { status: 204 }); },
    origin: 'http://localhost',
    authKey: () => null,
  });
  pending.defer(item('take 1', [], { commit: () => http.deleteSession('take 1') }));
  dom.window.dispatchEvent(new dom.window.Event('pagehide'));
  assert.deepEqual(calls, [{ url: '/api/v1/sessions/take%201', init: { method: 'DELETE', keepalive: true } }]);
});
