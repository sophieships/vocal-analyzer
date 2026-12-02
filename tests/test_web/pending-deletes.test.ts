import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import '../web_golden/worker-url.mjs';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))(
  'jsdom'
);
// The module builds its page-wide bar when it loads, so a page exists first.
const shell = new JSDOM('<body></body>', { url: 'http://localhost/#practice' });
Object.assign(globalThis, { window: shell.window, document: shell.window.document });
const modules = async () => ({
  ...(await import('../../web/app/pending-deletes')),
  ...(await import('../../web/app/application/http')),
});
type DeferredDelete = Parameters<
  ReturnType<typeof import('../../web/app/pending-deletes').createPendingDeletes>['defer']
>[0];

// A clock the test advances by hand; nothing runs until it does.
function fakeClock() {
  let now = 0;
  let next = 0;
  const timers = new Map<number, { at: number; fn: () => void }>();
  return {
    now: () => now,
    setTimeout(fn: () => void, ms: number) {
      next += 1;
      timers.set(next, { at: now + ms, fn });
      return next;
    },
    clearTimeout(handle: unknown) {
      timers.delete(handle as number);
    },
    /** How many timers are waiting to run. */
    waiting: () => timers.size,
    async advance(ms: number) {
      now += ms;
      for (const [handle, timer] of [...timers]) {
        if (timer.at > now) continue;
        timers.delete(handle);
        timer.fn();
      }
      for (let i = 0; i < 5; i += 1) await new Promise((r) => setImmediate(r));
    },
  };
}

async function page() {
  const { createPendingDeletes } = await modules();
  const dom = new JSDOM(
    '<body><ul><li><button id="r1">r1</button></li><li><button id="r2">r2</button></li></ul></body>',
    { url: 'http://localhost/#practice' }
  );
  const clock = fakeClock();
  const pending = createPendingDeletes({
    window: dom.window,
    document: dom.window.document,
    delayMs: 8000,
    setTimeout: clock.setTimeout,
    clearTimeout: clock.clearTimeout,
    now: clock.now,
  });
  const bar = () => dom.window.document.querySelector('.va-undo') as HTMLElement;
  return { dom, doc: dom.window.document as Document, clock, pending, bar };
}

// A delete that records what happened to it.
function item(
  id: string,
  events: string[],
  overrides: Partial<DeferredDelete> = {}
): DeferredDelete {
  return {
    keys: ['session:' + id],
    label: id + '.wav',
    hide: () => {
      events.push('hide ' + id);
    },
    commit: async () => {
      events.push('commit ' + id);
    },
    restore: () => {
      events.push('restore ' + id);
    },
    committed: () => {
      events.push('committed ' + id);
    },
    failed: (error) => {
      events.push('failed ' + id + ': ' + (error as Error).message);
    },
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
  assert.equal(bar().textContent, 'Deleted s1.wavUndo');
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

test('Undo tells the delete it was undone after restoring it, and a failed commit does not', async () => {
  const { clock, pending, bar } = await page();
  const events: string[] = [];
  pending.defer(
    item('s1', events, {
      undone: () => {
        events.push('undone s1');
      },
    })
  );
  (bar().querySelector('button') as HTMLButtonElement).click();
  pending.defer(
    item('s2', events, {
      undone: () => {
        events.push('undone s2');
      },
      commit: async () => {
        events.push('commit s2');
        throw new Error('500');
      },
    })
  );
  await clock.advance(8000);
  assert.deepEqual(events, [
    'hide s1',
    'restore s1',
    'undone s1',
    'hide s2',
    'commit s2',
    'restore s2',
    'failed s2: 500',
  ]);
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

test('a second delete sends the first and takes the bar', async () => {
  const { clock, pending, bar } = await page();
  const events: string[] = [];
  pending.defer(item('s1', events));
  await clock.advance(5000);
  pending.defer(item('s2', events, { label: '4 takes from today' }));
  await clock.advance(0);
  assert.deepEqual(events, ['hide s1', 'commit s1', 'hide s2', 'committed s1']);
  assert.equal(bar().querySelector('.va-undo__text')!.textContent, 'Deleted 4 takes from today');

  // The second delete has its own full 8 s.
  await clock.advance(7999);
  assert.deepEqual(events, ['hide s1', 'commit s1', 'hide s2', 'committed s1']);
  await clock.advance(1);
  assert.deepEqual(events, [
    'hide s1',
    'commit s1',
    'hide s2',
    'committed s1',
    'commit s2',
    'committed s2',
  ]);
});

test('Undo restores only the delete the bar names', async () => {
  const { clock, pending, bar } = await page();
  const events: string[] = [];
  pending.defer(item('s1', events));
  pending.defer(item('p1', events, { keys: ['practice:p1', 'session:s9'] }));
  assert.equal(pending.isPending('session:s9'), true);
  (bar().querySelector('button') as HTMLButtonElement).click();
  await clock.advance(8000);
  assert.deepEqual(events, ['hide s1', 'commit s1', 'hide p1', 'restore p1', 'committed s1']);
  assert.equal(pending.isPending('session:s9'), false);
});

test('the timer stops while the pointer is over the bar and runs out its time after', async () => {
  const { dom, clock, pending, bar } = await page();
  const events: string[] = [];
  pending.defer(item('s1', events));
  await clock.advance(3000);
  bar().dispatchEvent(new dom.window.MouseEvent('mouseenter'));
  await clock.advance(60000);
  assert.deepEqual(events, ['hide s1']);
  bar().dispatchEvent(new dom.window.MouseEvent('mouseleave'));
  await clock.advance(4999);
  assert.deepEqual(events, ['hide s1']);
  await clock.advance(1);
  assert.deepEqual(events, ['hide s1', 'commit s1', 'committed s1']);
});

// A bar that hides under the pointer or with focus in it gets no mouseleave or focusout, in
// Firefox or after a tap on a phone, so the next delete would otherwise open held.
test('Undo pressed with the pointer over the bar leaves the next delete its 8 s', async () => {
  const { dom, clock, pending, bar } = await page();
  const events: string[] = [];
  pending.defer(item('s1', events));
  bar().dispatchEvent(new dom.window.MouseEvent('mouseenter'));
  const undo = bar().querySelector('button') as HTMLButtonElement;
  undo.focus();
  undo.click();
  pending.defer(item('s2', events));
  assert.equal(bar().hasAttribute('data-held'), false);
  await clock.advance(8000);
  assert.deepEqual(events, ['hide s1', 'restore s1', 'hide s2', 'commit s2', 'committed s2']);
});

test('the timer stops while focus is in the bar', async () => {
  const { doc, clock, pending, bar } = await page();
  const events: string[] = [];
  pending.defer(item('s1', events));
  await clock.advance(6000);
  (bar().querySelector('button') as HTMLButtonElement).focus();
  await clock.advance(60000);
  assert.deepEqual(events, ['hide s1']);
  (doc.getElementById('r1') as HTMLElement).focus();
  await clock.advance(2000);
  assert.deepEqual(events, ['hide s1', 'commit s1', 'committed s1']);
});

test('focus the page moves onto Undo leaves the timer running, and focus the person brings back holds it', async () => {
  const { doc, clock, pending, bar } = await page();
  const events: string[] = [];
  pending.defer(
    item('s1', events, {
      hide: () => {
        events.push('hide s1');
        pending.focusRowAt([], 0);
      },
    })
  );
  assert.equal(doc.activeElement, bar().querySelector('button'));
  await clock.advance(8000);
  assert.deepEqual(events, ['hide s1', 'commit s1', 'committed s1']);

  pending.defer(
    item('s2', events, {
      hide: () => {
        events.push('hide s2');
        pending.focusRowAt([], 0);
      },
    })
  );
  (doc.getElementById('r1') as HTMLElement).focus();
  (bar().querySelector('button') as HTMLButtonElement).focus();
  await clock.advance(60000);
  assert.deepEqual(events, ['hide s1', 'commit s1', 'committed s1', 'hide s2']);
});

test('leaving the screen sends the delete once, and a sub-route of the same screen does not', async () => {
  const { dom, clock, pending } = await page();
  const events: string[] = [];
  pending.defer(item('s1', events));
  dom.window.location.hash = '#practice/recent';
  dom.window.dispatchEvent(new dom.window.HashChangeEvent('hashchange'));
  await clock.advance(0);
  assert.deepEqual(events, ['hide s1']);
  dom.window.location.hash = '#progress';
  dom.window.dispatchEvent(new dom.window.HashChangeEvent('hashchange'));
  await clock.advance(8000);
  assert.deepEqual(events, ['hide s1', 'commit s1', 'committed s1']);
  assert.equal(clock.waiting(), 0);
});

test('a failed delete comes back with its error', async () => {
  const { clock, pending } = await page();
  const events: string[] = [];
  pending.defer(
    item('s1', events, {
      commit: async () => {
        events.push('commit s1');
        throw new Error('500');
      },
    })
  );
  await clock.advance(8000);
  assert.deepEqual(events, ['hide s1', 'commit s1', 'restore s1', 'failed s1: 500']);
});

test('rows stay pending until their own delete has been sent', async () => {
  const { clock, pending } = await page();
  const events: string[] = [];
  let release!: () => void;
  pending.defer(
    item('s1', events, {
      commit: () =>
        new Promise<void>((r) => {
          release = r;
        }),
    })
  );
  await clock.advance(8000);
  assert.equal(pending.isPending('session:s1'), true);
  release();
  await clock.advance(0);
  assert.equal(pending.isPending('session:s1'), false);
});

test('a confirmed delete is sent at once with no bar, and its row stays pending until it settles', async () => {
  const { clock, pending, bar } = await page();
  const events: string[] = [];
  let release!: () => void;
  const sent = pending.send(
    item('s1', events, {
      commit: () => {
        events.push('commit s1');
        return new Promise<void>((r) => {
          release = r;
        });
      },
    })
  );
  assert.deepEqual(events, ['hide s1', 'commit s1']);
  assert.equal(bar().hidden, true);
  assert.equal(clock.waiting(), 0);
  assert.equal(pending.isPending('session:s1'), true);
  release();
  await sent;
  assert.equal(pending.isPending('session:s1'), false);
  assert.deepEqual(events, ['hide s1', 'commit s1', 'committed s1']);
});

test('a confirmed delete that fails restores its row with its error', async () => {
  const { pending } = await page();
  const events: string[] = [];
  const restoredWhilePending: boolean[] = [];
  await pending.send(
    item('s1', events, {
      commit: async () => {
        events.push('commit s1');
        throw new Error('500');
      },
      restore: () => {
        events.push('restore s1');
        restoredWhilePending.push(pending.isPending('session:s1'));
      },
    })
  );
  assert.deepEqual(events, ['hide s1', 'commit s1', 'restore s1', 'failed s1: 500']);
  assert.deepEqual(
    restoredWhilePending,
    [false],
    'a refresh the restore starts lists the row again'
  );
});

test('an in-row delete hands its list the bar, which stands in the row and leaves the page foot', async () => {
  const { doc, clock, pending, bar } = await page();
  const events: string[] = [];
  const list = doc.querySelector('ul')!;
  pending.defer(item('s1', events, { inRow: { focusNext: () => events.push('focus next') } }));
  const slot = pending.inRowBar('session:s1');
  assert.equal(slot, bar());
  assert.equal(pending.inRowBar('session:s2'), null);
  list.prepend(slot!);
  assert.equal(list.firstElementChild!.className, 'va-undo va-undo--row');
  assert.equal(slot!.textContent, 'Deleted s1.wavUndo');
  pending.focusUndo();
  await clock.advance(8000);
  assert.deepEqual(events, ['hide s1', 'focus next', 'commit s1', 'committed s1']);
  assert.equal(pending.inRowBar('session:s1'), null);
  pending.defer(item('s2', events));
  assert.equal(bar().parentElement, doc.body);
  assert.equal(bar().className, 'va-undo');
});

test('Undo on an in-row bar restores the row and leaves focus to the restore', async () => {
  const { doc, clock, pending, bar } = await page();
  const events: string[] = [];
  pending.defer(item('s1', events, { inRow: { focusNext: () => events.push('focus next') } }));
  doc.querySelector('ul')!.prepend(pending.inRowBar('session:s1')!);
  pending.focusUndo();
  (bar().querySelector('button') as HTMLButtonElement).click();
  await clock.advance(8000);
  assert.deepEqual(events, ['hide s1', 'restore s1']);
  assert.equal(bar().hidden, true);
});

test('focus moves to the next row after a delete, and to Undo when no row is left', async () => {
  const { doc, pending, bar } = await page();
  const rows = () => doc.querySelectorAll('li');
  pending.focusRowAt(rows(), 0);
  assert.equal(doc.activeElement!.id, 'r1');
  pending.focusRowAt(rows(), 5);
  assert.equal(doc.activeElement!.id, 'r2');
  pending.defer(item('r2', []));
  pending.focusRowAt([], 0);
  assert.equal(doc.activeElement, bar().querySelector('button'));
});

test('when Undo closes the bar from focus, focus returns to where the delete left it', async () => {
  const { doc, clock, pending, bar } = await page();
  const events: string[] = [];
  pending.defer(
    item('s1', events, {
      hide: () => {
        (doc.getElementById('r2') as HTMLElement).focus();
      },
    })
  );
  (bar().querySelector('button') as HTMLElement).focus();
  (bar().querySelector('button') as HTMLElement).click();
  assert.equal(doc.activeElement!.id, 'r2');
});

test('the server build sends a flushed delete with keepalive', async () => {
  const { dom, pending } = await page();
  const { createHttpApplication } = await modules();
  const calls: Array<{ url: string; init: RequestInit | undefined }> = [];
  const http = createHttpApplication({
    fetch: async (input, init) => {
      calls.push({ url: String(input), init });
      return new Response(null, { status: 204 });
    },
    origin: 'http://localhost',
    authKey: () => null,
  });
  pending.defer(item('take 1', [], { commit: () => http.deleteSession('take 1') }));
  dom.window.dispatchEvent(new dom.window.Event('pagehide'));
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, '/api/v1/sessions/take%201');
  assert.equal(calls[0].init?.method, 'DELETE');
  assert.equal(calls[0].init?.keepalive, true);
});
