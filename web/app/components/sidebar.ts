import { el } from '../shared/dom-helpers';
import { brandMark } from './brand-mark';
import { iconButton } from './button';
import { chip } from './chip';
import { markCurrent } from './current-link';
import { icon } from './icons';
import { NAV_ITEMS } from './nav-items';

// Sidebar (640 px and up): the brand, the four destinations, and at the foot Help, the Offline
// chip and the theme toggle. CSS collapses it to its icons under 1280 px and while a take is in
// progress (html[data-take]); the labels stay in the DOM as the links' names.
export function sidebar(options: {
  onNavigate: (event: MouseEvent) => void;
  onToggleTheme: () => void;
  onOffline: () => void;
}) {
  const links = NAV_ITEMS.map(([route, text, name]) =>
    el('a', {
      class: 'va-sidebar__link',
      attrs: { href: '#' + route, 'data-route': route },
      on: { click: options.onNavigate },
      children: [icon(name, 24), el('span', { class: 'va-sidebar__label', text })],
    })
  );
  const offline = chip({ text: 'Offline', icon: 'wifi-off', onPress: options.onOffline });
  offline.hidden = true;
  const themeToggle = iconButton('sun', '') as HTMLButtonElement;
  themeToggle.addEventListener('click', options.onToggleTheme);
  const help = el('a', {
    class: 'va-sidebar__link va-sidebar__help',
    attrs: { href: '/docs/', target: '_blank', rel: 'noopener' },
    children: [icon('circle-help', 24), el('span', { class: 'va-sidebar__label', text: 'Help' })],
  });
  const root = el('aside', {
    class: 'va-sidebar',
    children: [
      el('a', {
        class: 'va-sidebar__brand',
        attrs: { href: '#practice', 'aria-label': 'Vocal Analyzer' },
        on: { click: options.onNavigate },
        children: [
          brandMark(32),
          el('span', { class: 'va-wordmark va-sidebar__label', text: 'Vocal Analyzer' }),
        ],
      }),
      el('nav', { class: 'va-sidebar__nav', attrs: { 'aria-label': 'Main' }, children: links }),
      el('div', { class: 'va-sidebar__foot', children: [help, offline, themeToggle] }),
    ],
  });
  return {
    root,
    setCurrent(route: string) {
      markCurrent(links, route);
    },
    setTheme(theme: 'light' | 'dark') {
      const next = theme === 'dark' ? 'light' : 'dark';
      themeToggle.replaceChildren(icon(next === 'light' ? 'sun' : 'moon'));
      themeToggle.setAttribute('aria-label', 'Switch to ' + next + ' theme');
    },
    setOffline(isOffline: boolean) {
      offline.hidden = !isOffline;
    },
  };
}
