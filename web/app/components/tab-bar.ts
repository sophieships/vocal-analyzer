import { el } from '../shared/dom-helpers';
import type { actionCircle } from './action-circle';
import { markCurrent } from './current-link';
import { icon, type IconName } from './icons';

const TABS: Array<[route: string, label: string, icon: IconName]> = [
  ['home', 'Home', 'house'], ['studio', 'Studio', 'library'], ['settings', 'Settings', 'settings'],
];

// Tab bar (phones): Home · Studio · the action circle · Settings. The current tab carries
// .is-current and aria-current="page"; Practice has no tab, the circle leads there.
export function tabBar(circle: ReturnType<typeof actionCircle>) {
  const tabs = TABS.map(([route, text, name]) => el('a', {
    class: 'va-tab', attrs: { href: '#' + route, 'data-route': route },
    children: [icon(name, 24), el('span', { class: 'va-tab__label', text })],
  }));
  const root = el('nav', { class: 'va-tabbar', attrs: { 'aria-label': 'Main' },
    children: [tabs[0], tabs[1], circle.root, tabs[2]] });
  return {
    root,
    setCurrent(route: string) { markCurrent(tabs, route); },
  };
}
