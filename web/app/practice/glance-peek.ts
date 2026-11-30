/*
 * Peek in Glance (PRACTICE.md decision 5): pressing and holding the gauge or its "Hold to peek"
 * button, hovering it with a mouse, or holding Space (practice-controls.ts takeKeys) shows the
 * whole gauge, number and pill included, until the hold ends. The page carries `data-peek` while
 * it lasts; the stylesheet keeps Glance's dimming off while it is set.
 */
import { icon } from '../components/icons';
import { el } from '../shared/dom-helpers';

/** Starts or ends a peek on Practice's page. */
export function setPeek(main: HTMLElement, on: boolean) {
  if (on !== main.hasAttribute('data-peek')) main.toggleAttribute('data-peek', on);
}

export function glancePeek(main: HTMLElement) {
  const set = (on: boolean) => setPeek(main, on);
  const button = el('button', {
    class: 'va-practice__peek',
    attrs: { type: 'button' },
    children: [icon('eye', 24), el('span', { text: 'Hold to peek' })],
  });
  // Focus or the window leaving ends a hold whose release this page would never see.
  window.addEventListener('blur', () => set(false));
  return {
    button,
    /** Pressing and holding anywhere on `zone` peeks until the press ends. */
    hold(zone: HTMLElement) {
      zone.addEventListener('pointerdown', (event) => {
        if (event.button !== 0 || main.getAttribute('data-fb') !== 'glance') return;
        set(true);
        if (zone.setPointerCapture) zone.setPointerCapture(event.pointerId);
      });
      for (const type of ['pointerup', 'pointercancel', 'lostpointercapture'])
        zone.addEventListener(type, () => set(false));
      // A long press on a phone opens the context menu; in Glance the press is the peek.
      zone.addEventListener('contextmenu', (event) => {
        if (main.getAttribute('data-fb') === 'glance') event.preventDefault();
      });
    },
  };
}
