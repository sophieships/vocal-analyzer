import { el, type Inline, inlineNodes } from '../shared/dom-helpers';
import { button } from './button';
import { icon, type IconName } from './icons';

type NoticeKind = 'progress' | 'warning' | 'error' | 'offline' | 'finished';

interface NoticeAction {
  label: string;
  /** Secondary unless given; Primary for the recovering action of a notice that holds the page's one decision; Quiet for a dismissal such as "Got it". */
  kind?: 'primary' | 'secondary' | 'quiet';
  onPress(this: void): void;
}

interface NoticeProps {
  kind: NoticeKind;
  /** What happened, in the person's terms. */
  title: string;
  /** What it means for them, what is kept, and what to do. */
  caption?: Inline;
  /** A short list or a player. */
  body?: Node | null;
  /** A progress notice's bar, 0 to 1; setNoticeProgress moves it. */
  fraction?: number;
  /** At most two, the recovering one first. */
  actions?: NoticeAction[];
}

// The icon names the kind, never the subject. Finished is a check in text 2, never green.
const KIND_ICONS: Record<NoticeKind, IconName> = {
  progress: 'loader-circle',
  warning: 'triangle-alert',
  error: 'circle-x',
  offline: 'wifi-off',
  finished: 'check',
};

const percent = (fraction: number) => Math.max(0, Math.min(100, Math.round(fraction * 100)));

function progressBar(fraction: number, label: string) {
  const bar = el('div', {
    class: 'va-notice__bar',
    attrs: {
      role: 'progressbar',
      'aria-label': label,
      'aria-valuemin': '0',
      'aria-valuemax': '100',
    },
    children: [el('i')],
  });
  setBar(bar, fraction);
  return bar;
}

function setBar(bar: Element, fraction: number) {
  const value = percent(fraction);
  bar.setAttribute('aria-valuenow', String(value));
  (bar.firstElementChild as HTMLElement).style.width = value + '%';
}

/** Moves a progress notice's bar and, when given, rewrites its caption, keeping the notice and its focus. */
export function setNoticeProgress(node: HTMLElement, fraction: number, caption?: string) {
  const bar = node.querySelector('.va-notice__bar');
  if (bar) setBar(bar, fraction);
  const text = node.querySelector('.va-notice__caption');
  // The notice is a live region: rewriting the same words would have a screen reader repeat them.
  if (text && caption !== undefined && text.textContent !== caption) text.textContent = caption;
}

// Notice: icon, title, caption, optional body and up to two actions. Error is the only red in
// the app and is role=alert; the other kinds are role=status. Events: each action's onPress.
export function notice(props: NoticeProps): HTMLElement {
  const actions = props.actions || [];
  if (actions.length > 2)
    throw new RangeError('A notice has at most two actions, not ' + actions.length);
  return el('section', {
    class: 'va-notice va-notice--' + props.kind,
    attrs: { role: props.kind === 'error' ? 'alert' : 'status' },
    children: [
      el('span', { class: 'va-notice__icon', children: [icon(KIND_ICONS[props.kind])] }),
      el('div', {
        class: 'va-notice__text',
        children: [
          el('p', { class: 'va-notice__title', text: props.title }),
          props.caption
            ? el('p', { class: 'va-notice__caption', children: inlineNodes(props.caption) })
            : null,
          props.fraction === undefined ? null : progressBar(props.fraction, props.title),
          props.body ? el('div', { class: 'va-notice__body', children: [props.body] }) : null,
        ],
      }),
      actions.length
        ? el('div', {
            class: 'va-notice__actions',
            children: actions.map((action) =>
              button({
                label: action.label,
                kind: action.kind || 'secondary',
                dense: true,
                onPress: action.onPress,
              })
            ),
          })
        : null,
    ],
  });
}
