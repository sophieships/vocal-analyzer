// What Practice shows around an interruption, read for the jsdom flow harnesses: the notices above
// the content, the recap and interruption action bar, and the transport circle's label.

import { text } from './practice_flow_fixture.mjs';

export const buttonKind = (node) => [
  text(node),
  /va-btn--(primary|secondary|quiet)/.exec(node.className)?.[1] ?? null,
];

// Each notice above Practice's content: its kind, title, caption, actions as [label, kind], and
// whether it holds the focus.
export function notices(ctx) {
  return [...ctx.ui.noticeSlot.querySelectorAll('.va-notice')].map((node) => ({
    kind: /va-notice--(\w+)/.exec(node.className)[1],
    title: text(node.querySelector('.va-notice__title')),
    caption: node.querySelector('.va-notice__caption')
      ? text(node.querySelector('.va-notice__caption'))
      : null,
    actions: [...node.querySelectorAll('.va-notice__actions button')].map(buttonKind),
    focused: ctx.window.document.activeElement === node,
  }));
}

// The recap and interruption action bar: each button as [label, kind].
export const actionBar = (ctx) =>
  [...ctx.window.document.querySelectorAll('.va-action-bar:not(.va-action-bar--recap) button')].map(
    buttonKind
  );

// The transport circle's label: Start, Stop, or Try again after a problem.
export const circle = (ctx) => text(ctx.ui.transport.root.querySelector('.va-transport__label'));

// The notices, the action bar and the circle together, beside a snapshot.
export const interruptionView = (ctx) => ({
  notices: notices(ctx),
  actionBar: actionBar(ctx),
  circle: circle(ctx),
});

// Presses the button labeled `label` inside `root`.
export const press = (ctx, root, label) =>
  ctx.click([...root.querySelectorAll('button')].find((node) => text(node) === label));
