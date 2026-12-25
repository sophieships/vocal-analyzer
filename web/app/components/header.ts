import { el, setText } from '../shared/dom-helpers';
import { brandMark } from './brand-mark';
import { chip } from './chip';
import { icon } from './icons';
import { iconButton } from './button';

export type HeaderState = 'rest' | 'scrolled' | 'back' | 'running';

export interface HeaderBack {
  /** The back button's visible text, e.g. "Recordings"; it is also named "Back to <label>". */
  label: string;
  /** The title slot beside it, e.g. the open recording's name. */
  title: string;
  onBack: () => void;
  /** Up to two trailing icon buttons. */
  actions?: HTMLElement[];
}

// Header/Phone: `data-state` picks Rest (wordmark), Scrolled (page name), Back (back button and a
// title) or Running (the slot a running take fills). From 640 px the sidebar replaces it.
export function header(options: {
  onNavigate: (event: MouseEvent) => void;
  onToggleTheme: () => void;
  onOffline: () => void;
}) {
  const backText = el('span', { class: 'va-header__back-text' });
  const back = el('button', {
    class: 'va-btn va-header__back',
    attrs: { type: 'button', hidden: true },
    children: [icon('chevron-left'), backText],
  });
  const title = el('span', { class: 'va-header__title', attrs: { hidden: true } });
  const actions = el('div', { class: 'va-header__actions', attrs: { hidden: true } });
  const slot = el('div', { class: 'va-header__slot', attrs: { hidden: true } });
  const offline = chip({ text: 'Offline', icon: 'wifi-off', onPress: options.onOffline });
  offline.hidden = true;
  const themeToggle = iconButton('sun', '') as HTMLButtonElement;
  themeToggle.addEventListener('click', options.onToggleTheme);
  const root = el('header', {
    class: 'va-header',
    attrs: { 'data-state': 'rest' },
    children: [
      el('div', {
        class: 'va-header__inner',
        children: [
          el('div', {
            class: 'va-header__left',
            children: [
              el('a', {
                class: 'va-header__brand',
                attrs: { href: '#practice' },
                on: { click: options.onNavigate },
                children: [
                  brandMark(28),
                  el('span', { class: 'va-wordmark', text: 'Vocal Analyzer' }),
                ],
              }),
              back,
              title,
            ],
          }),
          slot,
          el('div', { class: 'va-header__right', children: [actions, offline, themeToggle] }),
        ],
      }),
    ],
  });
  let onBack: (() => void) | null = null;
  back.addEventListener('click', () => onBack?.());

  return {
    root,
    setState(state: HeaderState, pageName = '') {
      root.dataset.state = state;
      title.hidden = state !== 'scrolled' && state !== 'back';
      if (state === 'scrolled') setText(title, pageName);
      back.hidden = actions.hidden = state !== 'back';
      slot.hidden = state !== 'running';
    },
    setBack(config: HeaderBack) {
      onBack = config.onBack;
      setText(backText, config.label);
      back.setAttribute('aria-label', 'Back to ' + config.label);
      setText(title, config.title);
      actions.replaceChildren(...(config.actions || []).slice(0, 2));
    },
    focusBack() {
      if (!back.hidden) back.focus();
    },
    setSlot(content: Node | null) {
      slot.replaceChildren(...(content ? [content] : []));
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
