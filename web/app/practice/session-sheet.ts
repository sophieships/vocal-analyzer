/*
 * The session sheet (PRACTICE.md decision 12): the session header opens it. It lists the stages,
 * done ones with a neutral check and "Saved", the current one with "Now"; choosing a stage makes
 * it the active one between takes. Switching to free practice during a take stops it for review.
 */
import { button } from '../components/button';
import { icon } from '../components/icons';
import { openSheet } from '../components/sheet';
import { el } from '../shared/dom-helpers';
import {
  currentStageIndex,
  goToStage,
  railLocked,
  stageCaption,
  switchToFreePractice,
} from './session-ladder';
import type { PracticeSurface } from './surface';
import { takeKind } from './take-machine';
import { stop } from './transport';

function minutesText(seconds: number) {
  const minutes = Math.round(seconds / 60);
  return minutes === 1 ? 'about 1 minute' : 'about ' + minutes + ' minutes';
}

export function openSessionSheet(surface: PracticeSurface, opener: HTMLElement) {
  const { state } = surface;
  const v = state.sessionMachine?.view();
  if (!v || v.free) return;
  const take = state.liveTake?.machine;
  const title = v.title || "Today's session";
  const total = v.stages.reduce((sum, stage) => sum + (stage.durationS ?? 0), 0);
  const stages = v.stages.map((stage, i) => {
    const current = i === currentStageIndex(state, v);
    const done = stage.status === 'done';
    const marker = el('span', {
      class: 'va-session-sheet__marker',
      attrs: { 'aria-hidden': 'true' },
      text: done ? null : i + 1,
      children: [done ? icon('check', 16) : null],
    });
    if (done) marker.setAttribute('data-done', '');
    const row = el('button', {
      class: 'va-session-sheet__stage',
      attrs: { type: 'button' },
      on: {
        click: () => {
          sheet.close();
          goToStage(surface, i);
        },
      },
      children: [
        marker,
        el('span', {
          class: 'va-session-sheet__name',
          children: [
            el('span', { text: stage.title }),
            el('span', { class: 'va-caption', text: stageCaption(stage) }),
          ],
        }),
        el('span', {
          class: 'va-session-sheet__state',
          text: current ? 'Now' : done ? 'Saved' : '',
        }),
      ],
    });
    const item = el('li', { children: [row] });
    if (current) item.setAttribute('aria-current', 'step');
    return { row, item };
  });
  const free = button({
    label: 'Switch to free practice',
    kind: 'secondary',
    onPress: () => {
      sheet.close();
      if (takeKind(state) === 'running') stop(surface, true);
      else switchToFreePractice(surface);
    },
  });
  const note = el('p', { class: 'va-caption' });
  function syncControls() {
    const locked = railLocked(state);
    const running = takeKind(state) === 'running';
    for (const { row } of stages) row.disabled = locked;
    free.disabled = locked && !running;
    note.hidden = !locked;
    note.textContent = running
      ? 'Switching stops this take so you can review it.'
      : 'Save or discard this take before choosing a stage or switching to free practice.';
  }
  syncControls();
  const unsubscribe = take?.subscribe(syncControls);
  const sheet = openSheet({
    label: title,
    opener,
    className: 'va-session-sheet',
    onClose: unsubscribe,
    content: [
      el('h2', { class: 'va-sheet__title', text: title }),
      el('p', {
        class: 'va-caption',
        text:
          "Today's session, " +
          v.stages.length +
          ' stages' +
          (total ? ', ' + minutesText(total) : ''),
      }),
      el('ol', {
        class: 'va-session-sheet__stages',
        attrs: { 'aria-label': 'Stages' },
        children: stages.map(({ item }) => item),
      }),
      el('p', {
        class: 'va-caption',
        text: 'Feedback comes from Take settings, the same for every stage. A carryover stage is always Blind.',
      }),
      free,
      note,
    ],
  });
}
