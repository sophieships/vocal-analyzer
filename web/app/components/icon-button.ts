import { el } from '../shared/dom-helpers';
import { icon, type IconName } from './icons';

// Button, kind Icon: a 44 px square with an icon and an aria-label. A link when it navigates.
export function iconButton(name: IconName, label: string, href?: string): HTMLButtonElement | HTMLAnchorElement {
  const attrs: Record<string, string> = { 'aria-label': label };
  if (href) attrs.href = href;
  else attrs.type = 'button';
  return el(href ? 'a' : 'button', { class: 'va-btn va-btn--icon', attrs, children: [icon(name)] });
}
