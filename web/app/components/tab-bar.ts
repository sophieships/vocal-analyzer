import { el } from '../shared/dom-helpers';
import { markCurrent } from './current-link';
import { icon } from './icons';
import { NAV_ITEMS } from './nav-items';

// Tab bar (phones): Practice · Recordings · Progress · Settings, four equal tabs. The current tab
// carries .is-current and aria-current="page", and a pill behind its icon.
export function tabBar(options: { onNavigate: (event: MouseEvent) => void }) {
  const tabs = NAV_ITEMS.map(([route, text, name]) =>
    el('a', {
      class: 'va-tab',
      attrs: { href: '#' + route, 'data-route': route },
      on: { click: options.onNavigate },
      children: [
        el('span', { class: 'va-tab__icon', children: [icon(name, 24)] }),
        el('span', { class: 'va-tab__label', text }),
      ],
    })
  );
  const root = el('nav', { class: 'va-tabbar', attrs: { 'aria-label': 'Main' }, children: tabs });
  return {
    root,
    setCurrent(route: string) {
      markCurrent(tabs, route);
    },
  };
}
