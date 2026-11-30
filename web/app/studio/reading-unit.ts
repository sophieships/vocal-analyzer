/*
 * The reading's unit on screen (STUDIO.md, Reading items 1, 4 and 5; reading-unit-logic.ts holds the
 * numbers). From 640 px the transcript window, the timeline and the transport under it are sized
 * together to one window height, and the transport is pinned to the window's foot while its place
 * is below the edge. On a phone the timeline docks above the play bar while the
 * transcript is in the top half of the screen (brief answer 2), so the first screen keeps the
 * name, the headline and the three numbers; while it is docked the page follows playback in the
 * band between the header and the docked timeline (followBand). A take without a transcript
 * shows its timeline in the page instead.
 */
import { phoneLayout } from '../phone-layout';
import { PHONE_FLOW_LANES, PHONE_LANES, ROWS, unitLayout } from './reading-unit-logic';
import type { TimelineRenderer } from './timeline';
import type { FollowBand } from './transcript-follow';

/** The phone's header (tokens.css, --header-h-phone). */
const HEADER_PX = 56;

export interface UnitParts {
  transcript: HTMLElement;
  timeline: HTMLElement;
  /** The transport's section (#studio-player): its lower edge, 24 px under the transport, ends the unit. */
  player: HTMLElement;
  canvas: HTMLCanvasElement;
}

export function bindReadingUnit(parts: UnitParts, renderer: TimelineRenderer) {
  const phone = () => !!phoneLayout?.matches;

  /** Sizes the window and the lanes for the current window and transcript. */
  function fit() {
    if (phone()) {
      parts.transcript.style.removeProperty('--transcript-rows');
      parts.transcript.style.removeProperty('--transcript-cut');
      renderer.setLayout(parts.transcript.hidden ? PHONE_FLOW_LANES : PHONE_LANES);
      syncDockHeight();
      return;
    }
    const rows = parts.transcript.querySelector<HTMLElement>('.va-transcript__rows');
    const showsTranscript = !parts.transcript.hidden && rows !== null;
    const showsTimeline = !parts.timeline.classList.contains('hidden');
    if (!showsTimeline) {
      parts.transcript.style.setProperty('--transcript-rows', String(ROWS));
      parts.transcript.style.removeProperty('--transcript-cut');
      return;
    }
    // The unit runs from the first section's top to the transport section's lower edge in its place
    // under the timeline, wherever the pinned transport is drawn.
    const top = (showsTranscript ? parts.transcript : parts.timeline).getBoundingClientRect().top;
    const bottom = parts.timeline.getBoundingClientRect().bottom + parts.player.offsetHeight;
    const chrome =
      bottom - top - (showsTranscript ? rows.offsetHeight : 0) - parts.canvas.offsetHeight;
    const layout = unitLayout({
      height: window.innerHeight,
      chrome,
      rowCount: showsTranscript ? rows.children.length : 0,
      rowsHeight: showsTranscript ? rows.scrollHeight : undefined,
    });
    parts.transcript.style.setProperty('--transcript-rows', String(layout.rows));
    parts.transcript.style.setProperty('--transcript-cut', layout.cut ? '0.5' : '0');
    renderer.setLayout(layout.lanes);
  }

  function setDocked(on: boolean) {
    if (on === parts.timeline.hasAttribute('data-docked')) return;
    parts.timeline.toggleAttribute('data-docked', on);
    // The docked canvas was not laid out while hidden; it takes its width now.
    if (on && phone()) renderer.setLayout(PHONE_LANES);
    syncDockHeight();
  }
  // The page pads its end by the dock's height, so what follows the transcript scrolls clear of it.
  function syncDockHeight() {
    const docked = phone() && parts.timeline.hasAttribute('data-docked');
    document.documentElement.style.setProperty(
      '--timeline-dock-h',
      (docked ? parts.timeline.offsetHeight : 0) + 'px'
    );
  }
  // Docked while the transcript reaches into the band from under the header to the middle of the
  // screen; the docked timeline covers the lower half, which the transcript scrolls up out of.
  // Keyboard focus in the transcript or the timeline docks it too, so Tab reaches the dock's
  // controls from a transcript too short to reach into the band. A take without a transcript has
  // nothing to dock beside: its timeline stays in the page.
  let inBand = false;
  const keyboardWithin = () => {
    const focused = document.activeElement;
    return (
      phone() &&
      focused !== null &&
      (parts.transcript.contains(focused) || parts.timeline.contains(focused)) &&
      focused.matches(':focus-visible')
    );
  };
  const syncDocked = () => setDocked(!parts.transcript.hidden && (inBand || keyboardWithin()));
  const observer =
    typeof IntersectionObserver === 'function'
      ? new IntersectionObserver(
          (entries) => {
            inBand = entries[entries.length - 1].isIntersecting;
            syncDocked();
          },
          { rootMargin: `-${HEADER_PX}px 0px -50% 0px` }
        )
      : null;
  observer?.observe(parts.transcript);
  document.addEventListener('focusin', syncDocked);
  // From 640 px the transport sticks 1 px past the window's foot while its place is below the edge
  // (studio-player.css), so pinned it never shows whole and its lower edge is under the window's.
  const pin =
    typeof IntersectionObserver === 'function'
      ? new IntersectionObserver(
          (entries) => {
            const { boundingClientRect, rootBounds } = entries[entries.length - 1];
            parts.player.toggleAttribute(
              'data-pinned',
              rootBounds !== null && boundingClientRect.bottom > rootBounds.bottom
            );
          },
          { threshold: [0, 1] }
        )
      : null;
  pin?.observe(parts.player);

  let pending = false;
  function refit() {
    if (pending) return;
    pending = true;
    requestAnimationFrame(() => {
      pending = false;
      fit();
    });
  }
  window.addEventListener('resize', refit);
  phoneLayout?.addEventListener('change', fit);
  // The transcript's header grows after the first fit when the edited words, which load after the
  // report, bring its controls or a longer caption; the unit fits again so the transport stays on screen.
  if (typeof ResizeObserver === 'function') new ResizeObserver(refit).observe(parts.transcript);

  /** On a phone with the timeline docked and drawn, the band from under the header to the timeline's top; null otherwise. */
  function followBand(): FollowBand | null {
    if (!phone() || !parts.timeline.hasAttribute('data-docked')) return null;
    const dock = parts.timeline.getBoundingClientRect();
    return dock.height > 0 ? { top: HEADER_PX, bottom: dock.top } : null;
  }

  return { fit, followBand };
}
