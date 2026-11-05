import { el, type Inline, inlineNodes } from '../shared/dom-helpers';
import { button } from './button';
import { icon, type IconName } from './icons';

type NoticeKind = 'progress' | 'warning' | 'error' | 'offline' | 'finished';

interface NoticeAction {
  label: string;
  /** Secondary unless given; Primary for the recovering action of a notice that holds the page's one decision; Quiet for a dismissal such as "Got it". */
  kind?: 'primary' | 'secondary' | 'quiet';
  onPress(): void;
}

interface NoticeProps {
  kind: NoticeKind;
  /** What happened, in the person's terms. */
  title: string;
  /** What it means for them, what is kept, and what to do. */
  caption?: Inline;
  /** A progress bar, a short list or a player. */
  body?: Node | null;
  /** At most two, the recovering one first. */
  actions?: NoticeAction[];
}

// The icon names the kind, never the subject. Finished is a check in text 2, never green.
const KIND_ICONS: Record<NoticeKind, IconName> = {
  progress: 'loader-circle', warning: 'triangle-alert', error: 'circle-x', offline: 'wifi-off', finished: 'check',
};

// Notice: icon, title, caption, optional body and up to two actions. Error is the only red in
// the app and is role=alert; the other kinds are role=status. Events: each action's onPress.
export function notice(props: NoticeProps): HTMLElement {
  const actions = props.actions || [];
  if (actions.length > 2) throw new RangeError('A notice has at most two actions, not ' + actions.length);
  return el('section', {
    class: 'va-notice va-notice--' + props.kind,
    attrs: { role: props.kind === 'error' ? 'alert' : 'status' },
    children: [
      el('span', { class: 'va-notice__icon', children: [icon(KIND_ICONS[props.kind])] }),
      el('div', { class: 'va-notice__text', children: [
        el('p', { class: 'va-notice__title', text: props.title }),
        props.caption ? el('p', { class: 'va-notice__caption', children: inlineNodes(props.caption) }) : null,
        props.body ? el('div', { class: 'va-notice__body', children: [props.body] }) : null,
      ] }),
      actions.length ? el('div', { class: 'va-notice__actions', children: actions.map(action => button({
        label: action.label, kind: action.kind || 'secondary', dense: true, onPress: action.onPress,
      })) }) : null,
    ],
  });
}
