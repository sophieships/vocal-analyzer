import { el } from '../shared/dom-helpers';
import { icon, type IconName } from './icons';

type ButtonKind = 'primary' | 'secondary' | 'quiet';

interface ButtonProps {
  label: string;
  /** Primary once per view. Secondary is also the destructive kind: the label says what goes. */
  kind: ButtonKind;
  /** 40 px drawn in dense rows; the hit area stays 44 px. */
  dense?: boolean;
  /** Put the reason in the label where there is room ("Save or discard the take first"). */
  disabled?: boolean;
  onPress?: () => void;
}

// Button, kinds Primary, Secondary and Quiet: 44 px (40 dense). Event: onPress on click.
export function button(props: ButtonProps): HTMLButtonElement {
  const node = el('button', {
    class: 'va-btn va-btn--' + props.kind + (props.dense ? ' va-btn--dense' : ''),
    text: props.label,
    attrs: { type: 'button' },
    on: { click: () => props.onPress?.() },
  });
  node.disabled = props.disabled === true;
  return node;
}

// Changes a Button's kind in place, as when Save becomes the primary action.
export function setButtonKind(node: HTMLButtonElement, kind: ButtonKind) {
  node.classList.remove('va-btn--primary', 'va-btn--secondary', 'va-btn--quiet');
  node.classList.add('va-btn--' + kind);
}

// Button, kind Icon: a 44 px square with an icon and an aria-label. A link when it navigates.
export function iconButton(
  name: IconName,
  label: string,
  href?: string
): HTMLButtonElement | HTMLAnchorElement {
  const attrs: Record<string, string> = { 'aria-label': label };
  if (href) attrs.href = href;
  else attrs.type = 'button';
  return el(href ? 'a' : 'button', { class: 'va-btn va-btn--icon', attrs, children: [icon(name)] });
}
