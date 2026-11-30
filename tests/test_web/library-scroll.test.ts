// The Studio library's scroll position across a reading, restored once its rows are laid out
// (web/app/studio/library-scroll.ts). The page here clamps scrollTo to its current height, the
// way a browser does while the library is still short.
import assert from 'node:assert/strict';
import test from 'node:test';
import {
  forgetLibraryScroll,
  leaveLibrary,
  showLibrary,
  showReading,
} from '../../web/app/studio/library-scroll';

const listeners = new Map<string, Set<() => void>>();
let observers: Array<{ grow(): void; disconnected: boolean }> = [];
const page = { height: 900, scrollY: 0 };
let timers: Array<() => void> = [];

Object.assign(globalThis, {
  window: {
    get scrollY() {
      return page.scrollY;
    },
    scrollTo({ top }: { top: number }) {
      page.scrollY = Math.min(top, page.height);
    },
    addEventListener(type: string, fn: () => void) {
      if (!listeners.has(type)) listeners.set(type, new Set());
      listeners.get(type)!.add(fn);
    },
    removeEventListener(type: string, fn: () => void) {
      listeners.get(type)?.delete(fn);
    },
    setTimeout(fn: () => void) {
      timers.push(fn);
      return timers.length;
    },
    clearTimeout(id: number) {
      timers[id - 1] = () => {};
    },
  },
  ResizeObserver: class {
    constructor(callback: () => void) {
      const self = {
        disconnected: false,
        grow: () => {
          if (!self.disconnected) callback();
        },
      };
      observers.push(self);
      Object.assign(this, {
        observe() {},
        disconnect() {
          self.disconnected = true;
        },
      });
    }
  },
});
const content = {} as HTMLElement;

function reset(height: number) {
  page.height = height;
  page.scrollY = 0;
  observers = [];
  timers = [];
  listeners.clear();
}
const grow = (height: number) => {
  page.height = height;
  observers.forEach((o) => o.grow());
};
// A row at `top` opens its reading; Back then finds the library `height` tall.
function backFrom(top: number, height: number) {
  page.height = Math.max(page.height, top);
  page.scrollY = top;
  leaveLibrary('seed-18');
  showReading('seed-18');
  page.height = height;
  showLibrary(content);
}

test('a library still short when Back returns reaches the old position as its rows arrive', () => {
  reset(885);
  backFrom(1171, 885);
  assert.equal(page.scrollY, 885);
  grow(1000);
  assert.equal(page.scrollY, 1000);
  grow(2400);
  assert.equal(page.scrollY, 1171);
  // Reached: later growth leaves the reader's position alone.
  page.scrollY = 1500;
  grow(3000);
  assert.equal(page.scrollY, 1500);
});

test('a library already laid out is restored at once and nothing keeps watching it', () => {
  reset(2400);
  backFrom(1171, 2400);
  assert.equal(page.scrollY, 1171);
  assert.equal(observers.length, 0);
});

test('the reader scrolling first, or the reading opening again, stops the restore', () => {
  reset(885);
  backFrom(1171, 885);
  listeners.get('wheel')!.forEach((fn) => fn());
  page.scrollY = 300;
  grow(2400);
  assert.equal(page.scrollY, 300);
  assert.equal(listeners.get('wheel')!.size, 0);

  reset(885);
  backFrom(1171, 885);
  showReading('seed-05');
  grow(2400);
  assert.equal(page.scrollY, 0);
});

test('a library that never grows enough stops being watched after the time limit', () => {
  reset(885);
  backFrom(1171, 885);
  timers.forEach((fn) => fn());
  page.scrollY = 0;
  grow(2400);
  assert.equal(page.scrollY, 0);
});

test('Back returns to where the library was when it opened the reading, and to the top otherwise', () => {
  reset(2400);
  page.scrollY = 1171;
  leaveLibrary('seed-18');
  assert.equal(showReading('seed-18'), true);
  assert.equal(page.scrollY, 0);
  assert.equal(showLibrary(content), true);
  assert.equal(page.scrollY, 1171);

  // A deep link opened the reading: the library was never left from a row.
  page.scrollY = 0;
  assert.equal(showReading('seed-05'), false);
  assert.equal(showLibrary(content), false);
  assert.equal(page.scrollY, 0);

  // The library opened another reading than the one that shows.
  page.scrollY = 800;
  leaveLibrary('seed-18');
  assert.equal(showReading('seed-05'), false);
  assert.equal(showLibrary(content), false);
  assert.equal(page.scrollY, 0);

  // Switching while Studio is not on screen keeps nothing.
  page.scrollY = 800;
  leaveLibrary('seed-18');
  forgetLibraryScroll();
  assert.equal(showReading('seed-18'), false);
});
