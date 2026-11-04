/*
 * The reading's unit on screen (STUDIO.md, Reading items 1, 4 and 5; reading-unit-logic.ts holds the
 * numbers). From 640 px the transcript window, the timeline and the transport under it are sized
 * together to one window height. On a phone the timeline docks above the play bar while the
 * transcript is in the top half of the screen (brief answer 2), so the first screen keeps the
 * name, the headline and the three numbers; while it is docked the page follows playback in the
 * band between the header and the docked timeline (followBand).
 */
import { phoneLayout } from '../phone-layout';
import { PHONE_LANES, ROWS, unitLayout } from './reading-unit-logic';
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
      renderer.setLayout(PHONE_LANES);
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
    // The unit runs from the first section's top to the transport section's lower edge.
    const top = (showsTranscript ? parts.transcript : parts.timeline).getBoundingClientRect().top;
    const bottom = parts.player.getBoundingClientRect().bottom;
    const chrome = bottom - top - (showsTranscript ? rows.offsetHeight : 0) - parts.canvas.offsetHeight;
    const layout = unitLayout({ height: window.innerHeight, chrome, rowCount: showsTranscript ? rows.children.length : 0,
      rowsHeight: showsTranscript ? rows.scrollHeight : undefined });
    parts.transcript.style.setProperty('--transcript-rows', String(layout.rows));
    parts.transcript.style.setProperty('--transcript-cut', layout.cut ? '0.5' : '0');
    renderer.setLayout(layout.lanes);
  }

  function setDocked(on: boolean) {
    if (on === parts.timeline.hasAttribute('data-docked')) return;
    parts.timeline.toggleAttribute('data-docked', on);
    // The docked canvas was not laid out while hidden; it takes its width now.
    if (on && phone()) renderer.setLayout(PHONE_LANES);
  }
  // Docked while the transcript reaches into the band from under the header to the middle of the
  // screen; the docked timeline covers the lower half, which the transcript scrolls up out of.
  const observer = typeof IntersectionObserver === 'function'
    ? new IntersectionObserver(entries => setDocked(entries[entries.length - 1].isIntersecting), { rootMargin: `-${HEADER_PX}px 0px -50% 0px` })
    : null;
  observer?.observe(parts.transcript);

  let pending = false;
  function refit() {
    if (pending) return;
    pending = true;
    requestAnimationFrame(() => { pending = false; fit(); });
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
