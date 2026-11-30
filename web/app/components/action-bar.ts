import { el } from '../shared/dom-helpers';
import { button } from './button';

interface BarAction {
  label: string;
  onPress(this: void): void;
}
interface RecoverAction extends BarAction {
  /** Secondary while the action is not yet the screen's primary one (Save before the rating). */
  kind?: 'primary' | 'secondary';
}

// Recap and interruption action bar (PRACTICE.md "Additions to the system"): on phones it takes
// the tab bar's place with two buttons, Discard (Secondary) and the recovering action (Primary).
// Events: each action's onPress.
export function actionBar(props: {
  label: string;
  discard: BarAction;
  recover: RecoverAction;
  className?: string;
}): HTMLElement {
  return el('div', {
    class: 'va-action-bar' + (props.className ? ' ' + props.className : ''),
    attrs: { role: 'group', 'aria-label': props.label },
    children: [
      button({ label: props.discard.label, kind: 'secondary', onPress: props.discard.onPress }),
      button({
        label: props.recover.label,
        kind: props.recover.kind ?? 'primary',
        onPress: props.recover.onPress,
      }),
    ],
  });
}
