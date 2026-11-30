import { el } from './shared/dom-helpers';
import { accessKeyRow } from './settings-access-key';
import { buildReferencesSection } from './settings-references';
import { buildDeviceSections } from './settings-device';
import { buildReminderSection } from './settings-reminder';
import { buildProfileSection } from './settings-profile';
import { buildDisplaySection } from './settings-display';
import { skeleton } from './components/skeleton';
import { settingsLayout } from './settings-index';
import { summaryRow, type SummaryRow } from './components/summary-row';
import { buildLayoutResetRow } from './settings-layout-reset';

export function buildSettingsShell(
  view: HTMLElement,
  analysisRows: Node[],
  refreshSummaries: () => void,
  reload: () => Promise<void>
) {
  // Hidden until the first load has filled in the targets, the environment's sections and the
  // packages, so the page lays out once and a control does not move while it is being pressed.
  // The Skeleton stands in for it meanwhile.
  const main = el('main', { class: 'va-settings', attrs: { hidden: true } });
  const outline = el('div', {
    class: 'va-settings',
    children: [
      skeleton({
        shapes: ['row', 'standing', 'standing', 'standing', 'row', 'row'],
        label: 'Loading Settings',
      }),
    ],
  });

  const buildChip = el('span', {});
  main.appendChild(
    el('header', {
      class: 'va-settings__head',
      children: [
        el('div', {
          class: 'va-settings__title',
          children: [el('h1', { class: 'va-page', text: 'Settings' }), buildChip],
        }),
        el('p', { class: 'va-body', text: 'Changes save as you make them.' }),
      ],
    })
  );
  const loadNotice = main.appendChild(el('div', {}));
  const body = main.appendChild(el('div', { attrs: { hidden: true } }));

  const accessKey = accessKeyRow(refreshSummaries);

  // A restore and its undo replace preferences and settings. Reading them again applies them on
  // every surface and redraws this page from them.
  const device = buildDeviceSections(reload, refreshSummaries);

  const rows: Record<string, SummaryRow> = {};
  const section = (id: string, title: string, content: Node[], build?: 'native' | 'browser') => {
    const row = summaryRow({ id: 'settings-' + id, title, content });
    if (build) row.root.setAttribute('data-' + build + '-settings', '');
    rows[id] = row;
    return row;
  };
  const sections = [
    section('display', 'Display', buildDisplaySection(refreshSummaries)),
    section('analysis', 'Analysis defaults', [...analysisRows, buildReferencesSection()]),
    section('storage', 'Storage and backup', device.storage, 'browser'),
    section('runtime', 'Analyzer', device.runtime, 'browser'),
    section('remote', 'Remote access', [accessKey.root], 'native'),
    section('layout', 'Layout and setup', [
      buildReminderSection(),
      buildLayoutResetRow(refreshSummaries),
    ]),
  ];

  const profile = buildProfileSection();
  profile.id = 'settings-profile';
  const layout = settingsLayout(profile, sections);
  body.appendChild(layout.root);
  window.addEventListener('online', refreshSummaries);
  window.addEventListener('offline', refreshSummaries);

  view.append(outline, main);
  return {
    outline,
    buildChip,
    loadNotice,
    body,
    layout,
    rows,
    authKeyInput: accessKey.input,
    authStatus: accessKey.status,
  };
}
