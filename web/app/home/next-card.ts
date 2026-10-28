/*
 * Home's one Next card (HOME.md, "What to do next"): the session plan the exercise library offers,
 * its length as the sum of the plan's stage durations, and the metric furthest outside its band.
 * Start opens Practice with the session ready; nothing records until the person starts a take.
 * Desktop draws a card, phone one 64 px row (web/ui-src/home.css).
 */
import { application } from '../application/bootstrap';
import { ApplicationError } from '../application/contracts';
import { button } from '../components/button';
import type * as HL from '../home-logic';
import { runtimeUsableWithoutAsking } from '../runtime-consent';
import { normalizePlan, type Plan } from '../session-plan-logic';
import { el } from '../shared/dom-helpers';

/**
 * The plan, or null. Home never asks for the runtime download: where the library needs it and it
 * is not installed (the browser build with recordings), Home shows no Next card.
 */
export function loadPlan(): Promise<Plan | null> {
  return application.getExercises(runtimeUsableWithoutAsking)
    .then(library => normalizePlan(library.session_plan), error => {
      if (error instanceof ApplicationError && error.code === 'CANCELLED') return null;
      throw error;
    });
}

export function nextCard(action: NonNullable<ReturnType<typeof HL.nextAction>>): HTMLElement {
  const start = button({ label: 'Start', kind: 'primary', onPress: () => { window.location.hash = 'practice'; } });
  // "Start practice" on desktop, "Start" on phone; one name for both.
  start.append(el('span', { class: 'va-next__wide', text: ' practice' }));
  start.setAttribute('aria-label', 'Start ' + action.title);
  return el('section', { class: 'va-next', attrs: { 'data-block': 'suggested_focus' }, children: [
    el('h2', { class: 'va-next__head', children: [
      el('span', { class: 'va-next__label', text: 'Next' }),
      el('span', { class: 'va-next__title', text: action.title }),
    ] }),
    el('p', { class: 'va-next__caption', text: action.caption }),
    el('p', { class: 'va-next__sentence', text: action.sentence }),
    start,
  ] });
}
