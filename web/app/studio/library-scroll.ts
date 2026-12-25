/*
 * The Studio library's scroll position across a reading. Opening a row or Compare
 * remembers where the library was; the reading starts at the top; Back puts the library where
 * the reader left it. The library can still be shorter at that moment (rows rendering under load,
 * a slow phone), which clamps the scroll short, so the position is applied again each time the
 * library grows until it is reached, the reader scrolls, the reading opens again, or three
 * seconds pass.
 */
const READER_INPUT = ['wheel', 'touchstart', 'keydown', 'pointerdown'] as const;
const GIVE_UP_MS = 3000;

let stopActive: (() => void) | null = null;

/** Stops a restore still waiting for the library to grow. */
function stopScrollRestore() {
  stopActive?.();
}

/** Scrolls the window to `top`, and again as `content` grows until it gets there. */
function restoreScroll(top: number, content: HTMLElement) {
  stopScrollRestore();
  // The page changes under the reader, so the scroll jumps: a smooth scroll (from a page-wide
  // scroll-behavior) would still run when the new page shows and take the reader's first scroll.
  const apply = () => window.scrollTo({ top, behavior: 'instant' });
  apply();
  if (Math.round(window.scrollY) >= Math.round(top) || typeof ResizeObserver !== 'function') return;
  const observer = new ResizeObserver(() => {
    apply();
    if (Math.round(window.scrollY) >= Math.round(top)) stop();
  });
  const timer = window.setTimeout(() => stop(), GIVE_UP_MS);
  function stop() {
    observer.disconnect();
    window.clearTimeout(timer);
    for (const type of READER_INPUT) window.removeEventListener(type, stop);
    stopActive = null;
  }
  for (const type of READER_INPUT) window.addEventListener(type, stop, { passive: true });
  observer.observe(content);
  stopActive = stop;
}

// The library page's scroll position when a row or Compare opened `arg`'s reading, and the one
// Back restores.
let leaving: { arg: string; scrollY: number } | null = null;
let returnTo: number | null = null;

/** Remembers where the library is as a row or Compare opens the reading at `arg`. */
export function leaveLibrary(arg: string) {
  leaving = { arg, scrollY: window.scrollY };
}

/**
 * The reading at `arg` is the page: it starts at the top, and the library's position is kept for
 * Back when the library opened `arg`. Returns whether it did.
 */
export function showReading(arg: string | null) {
  stopScrollRestore();
  const opened = leaving?.arg === arg ? leaving : null;
  leaving = null;
  returnTo = opened ? opened.scrollY : null;
  window.scrollTo({ top: 0, behavior: 'instant' }); // instant, as in restoreScroll
  return opened !== null;
}

/** The library is the page again: back to the kept position, or the top. Returns whether one was kept. */
export function showLibrary(library: HTMLElement) {
  const kept = returnTo !== null;
  leaving = null;
  restoreScroll(returnTo ?? 0, library);
  returnTo = null;
  return kept;
}

/**
 * Recordings was chosen from the sidebar or the tab bar: it opens at its top, not at a kept
 * position. `library` scrolls on its own as the rail beside a reading.
 */
export function showLibraryTop(library: HTMLElement) {
  stopScrollRestore();
  forgetLibraryScroll();
  library.scrollTop = 0;
}

/** Drops the kept positions, as the page switches while Studio is not on screen. */
export function forgetLibraryScroll() {
  leaving = returnTo = null;
}
