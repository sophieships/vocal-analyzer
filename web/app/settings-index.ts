import { el } from './shared/dom-helpers';
import { phoneLayout } from './phone-layout';
import { summaryLink, type SummaryRow } from './components/summary-row';

export interface SettingsLayout {
  root: HTMLElement;
  /** Words the Help and Privacy rows with whether the guide can open now. */
  showOnline(online: boolean): void;
}

// The More settings layout (SETTINGS.md "More settings"): on a phone, Profile and bands, then
// each section behind its Summary row, then Help, Privacy and Benchmarks; on a desktop every section
// open beside an index that ends with Help, Privacy and Benchmarks. `rows` are the sections' Summary rows.
export function settingsLayout(profile: HTMLElement, rows: SummaryRow[]): SettingsLayout {
  const sections = rows.map((row) => row.root);
  // The guide opens in a new tab, so leaving for it never ends a take, a recap waiting for Save
  // or an analysis running in this page. Benchmarks needs the installed build's history.
  const help = summaryLink({ title: 'Help', summary: '', href: '/docs/', newTab: true });
  const privacy = summaryLink({
    title: 'Privacy',
    summary: '',
    href: '/docs/privacy',
    newTab: true,
  });
  const benchmarks = el('li', {
    attrs: { 'data-native-settings': '', hidden: true },
    children: [
      summaryLink({
        title: 'Benchmarks',
        summary: "How the analyzer's measurements compare with recordings whose values are known.",
        href: '#benchmarks',
      }),
    ],
  });
  const links = el('ul', {
    class: 'va-settings__links',
    children: [el('li', { children: [help] }), el('li', { children: [privacy] }), benchmarks],
  });
  const column = el('div', {
    class: 'va-settings__sections',
    children: [
      profile,
      el('h2', { class: 'va-section va-settings__more', text: 'More settings' }),
      ...sections,
    ],
  });
  // Section entries scroll in place: the app's routes are hashes, so an anchor would leave Settings.
  const index: HTMLUListElement = el('ul', {
    children: [profile, ...sections].map((target) => {
      const title =
        target === profile ? 'Profile and bands' : target.querySelector('.va-section')!.textContent;
      const entry = el('button', {
        class: 'va-settings__index-link',
        text: title,
        attrs: { type: 'button' },
        on: {
          click: () => {
            index
              .querySelectorAll('[aria-current]')
              .forEach((link) => link.removeAttribute('aria-current'));
            entry.setAttribute('aria-current', 'true');
            target.scrollIntoView({ block: 'start' });
          },
        },
      });
      const item = el('li', { children: [entry] });
      for (const name of ['data-native-settings', 'data-browser-settings']) {
        if (target.hasAttribute(name)) {
          item.setAttribute(name, '');
          item.hidden = true;
        }
      }
      return item;
    }),
  });
  index.querySelector('button')!.setAttribute('aria-current', 'true');
  const nav = el('nav', {
    class: 'va-settings__index',
    attrs: { 'aria-label': 'Settings sections' },
    children: [index],
  });

  const showLayout = () => {
    const phone = !!phoneLayout?.matches;
    rows.forEach((row) => row.setCollapsible(phone));
    (phone ? column : nav).appendChild(links);
  };
  showLayout();
  phoneLayout?.addEventListener('change', showLayout);
  return {
    root: el('div', { class: 'va-settings__layout', children: [nav, column] }),
    showOnline(online) {
      help.querySelector('.va-summary__line')!.textContent = online
        ? 'Recording tips, what each measurement means, and your data.'
        : "The user guide opens once you're back online.";
      privacy.querySelector('.va-summary__line')!.textContent = online
        ? 'Where your recordings are kept, what the app downloads, and who can open them.'
        : "The user guide opens once you're back online.";
    },
  };
}
