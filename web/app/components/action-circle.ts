import { el, setText } from '../shared/dom-helpers';
import { icon, type IconName } from './icons';

export interface ActionCircleConfig {
  label: string;
  // The accessible name when the label alone would repeat a button on the page; it starts
  // with the label so speech input can still say what is shown.
  name?: string;
  icon: IconName;
  onActivate: () => void;
}

// Action circle: the tab bar's raised 60 px ink circle with its label under it. The circle
// shows what pressing it does on this page; `set` changes it in place.
export function actionCircle() {
  let current: ActionCircleConfig | null = null;
  const disc = el('span', { class: 'va-tab__circle', attrs: { 'aria-hidden': 'true' } });
  const label = el('span', { class: 'va-tab__label' });
  const button = el('button', { class: 'va-tab va-tab--practice', attrs: { type: 'button' },
    on: { click: () => current?.onActivate() }, children: [disc, label] });
  return {
    root: button,
    set(config: ActionCircleConfig) {
      if (current?.icon !== config.icon) disc.replaceChildren(icon(config.icon, 24));
      setText(label, config.label);
      if (config.name) button.setAttribute('aria-label', config.name);
      else button.removeAttribute('aria-label');
      current = config;
    },
  };
}
