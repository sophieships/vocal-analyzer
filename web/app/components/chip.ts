import { el } from '../shared/dom-helpers';
import { icon, type IconName } from './icons';

// Chip, kind Neutral: 28 px, surface 2 and text 2. A button when pressing it does something.
export function chip(text: string, iconName: IconName, onPress?: () => void): HTMLElement {
  const children = [icon(iconName, 16), el('span', { text })];
  return onPress
    ? el('button', { class: 'va-chip', attrs: { type: 'button' }, on: { click: onPress }, children })
    : el('span', { class: 'va-chip', children });
}
