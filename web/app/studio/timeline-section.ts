import { iconButton } from '../components/button';
import { explainControl } from '../components/explain-control';
import { openExplainSheet } from '../components/explain-sheet';
import { sectionHeader } from '../components/section-header';
import { segmented } from '../components/segmented';
import { prefs } from '../prefs';
import { RESONANCE_F1_F3_NAME } from '../settings-logic';
import { el, setText } from '../shared/dom-helpers';
import type { Hover, TimelineRenderer } from './timeline';
import type { Zoom } from './timeline-view';

const EXPLANATION =
  'Pitch and resonance over the recording, with its words. The shading on the pitch lane ' +
  'is your band. The resonance lane has no band, because it draws the spacing of your first three formants and ' +
  'your resonance band is a whole-recording measure. Press a lane to play from there. ' +
  "A dashed line along a lane's edge means the voice went beyond the lane's range.";
// Why the lane's number differs from the report's Resonance (decision B, 5 Nov 2026).
const NOT_IS =
  RESONANCE_F1_F3_NAME +
  ' is not the Resonance number at the top of the report. The lane is half the distance from F1 to F3 ' +
  'at each moment; Resonance fits a line through F1 to F4 over the whole recording, so the two can differ.';

/**
 * The Timeline section around the canvas (STUDIO.md, Reading item 5): the header with its title,
 * Explain control and caption ("Phrase 35, 3:47 to 3:52", "Whole take, 5:40"), the − and + zoom
 * buttons and the Phrase/Full shortcuts; and the cursor readout, a card beside the pointer with
 * the time, the word, the pitch with its band status and the resonance. Each load opens at the
 * "Timeline opens at" setting (Phrase without one).
 */
export function renderTimelineSection(section: HTMLElement, timeline: TimelineRenderer) {
  const head = section.querySelector<HTMLElement>('#timeline-head')!;
  const plot = section.querySelector<HTMLElement>('.va-timeline__plot')!;
  const opening: Zoom = prefs.get()?.display?.default_timeline_zoom === 'full' ? 'full' : 'phrase';
  const caption = el('span', { class: 'va-timeline__caption' });
  const zoom = segmented<Zoom>({
    label: 'Timeline zoom',
    value: opening,
    onChange: (mode) => timeline.setZoomMode(mode),
    options: [
      { value: 'phrase', label: 'Phrase' },
      { value: 'full', label: 'Full' },
    ],
  });
  const out = iconButton('minus', 'Zoom out');
  const into = iconButton('plus', 'Zoom in');
  // The Icon button of the frames: surface.1 with the line edge, as Secondary draws it.
  for (const button of [out, into]) button.classList.add('va-btn--secondary');
  out.addEventListener('click', () => timeline.zoomBy(-1));
  into.addEventListener('click', () => timeline.zoomBy(1));
  head.replaceChildren(
    sectionHeader({
      title: 'Timeline',
      id: 'timeline-title',
      explain: explainControl({
        metric: 'the timeline',
        onPress: (opener) =>
          openExplainSheet(
            {
              key: 'timeline',
              name: 'Timeline',
              explanation: EXPLANATION,
              notIs: NOT_IS,
              evidence: { metrics: [] },
            },
            opener
          ),
      }),
      controls: [out, into, zoom],
    })
  );
  head.querySelector('.va-section-header__title')!.appendChild(caption);
  const readout = el('div', {
    class: 'va-timeline__readout',
    attrs: { hidden: '', 'aria-hidden': 'true' },
  });
  plot.querySelector('.va-timeline__readout')?.remove();
  plot.appendChild(readout);
  timeline.onView((state) => {
    setText(caption, state.caption);
    zoom
      .querySelectorAll('.va-seg__btn')
      .forEach((btn, i) =>
        btn.setAttribute('aria-pressed', String((i === 0 ? 'phrase' : 'full') === state.zoom))
      );
  });
  timeline.onHover((hover) => showReadout(plot, readout, hover));
  timeline.setZoomMode(opening);
}

// The card sits right of the pointer, or left of it when the right edge is near. On a phone the
// docked section, not the plot, holds the card above the timeline, so the plot's offset counts.
function showReadout(plot: HTMLElement, card: HTMLElement, hover: Hover | null) {
  if (!hover) {
    card.hidden = true;
    return;
  }
  const r = hover.readout;
  const lines: Array<HTMLElement | null> = [
    el('div', {
      class: 'va-timeline__readout-line',
      children: [
        el('span', { class: 'va-timeline__readout-time', text: r.time }),
        r.word
          ? el('span', { class: 'va-timeline__readout-word', text: '“' + r.word + '”' })
          : null,
      ],
    }),
    r.pitch
      ? el('div', {
          class: 'va-timeline__readout-line',
          attrs: { 'data-state': r.pitch.state },
          children: [
            el('span', { class: 'va-timeline__readout-name', text: 'Pitch' }),
            el('span', { class: 'va-timeline__readout-value', text: r.pitch.text }),
            r.pitch.status
              ? el('span', { class: 'va-timeline__readout-status', text: r.pitch.status })
              : null,
          ],
        })
      : null,
    r.resonance
      ? el('div', {
          class: 'va-timeline__readout-line',
          children: [
            el('span', { class: 'va-timeline__readout-name', text: RESONANCE_F1_F3_NAME }),
            el('span', { class: 'va-timeline__readout-value', text: r.resonance }),
          ],
        })
      : null,
  ];
  card.replaceChildren(...lines.filter((node) => node !== null));
  card.hidden = false;
  const width = card.offsetWidth;
  const host = card.offsetParent instanceof HTMLElement ? card.offsetParent : plot;
  const base = host === plot ? 0 : plot.offsetLeft;
  const right = base + hover.x + 12 + width > (host === plot ? plot.clientWidth : host.clientWidth);
  card.style.left = base + (right ? Math.max(0, hover.x - 12 - width) : hover.x + 12) + 'px';
}
