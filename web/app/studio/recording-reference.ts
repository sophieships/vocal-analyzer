import { application } from '../application/bootstrap';
import type { SessionSummary } from '../application/generated';
import { button, iconButton } from '../components/button';
import { chip } from '../components/chip';
import { openSheet } from '../components/sheet';
import { prefs } from '../prefs';
import { el, errorMessage } from '../shared/dom-helpers';
import { comparePair } from './studio-library-logic';

export function isReference(id: string) {
  return Object.values(prefs.get()?.reference_recordings ?? {}).includes(id);
}

export async function referenceGoal() {
  try {
    const [config] = await Promise.all([application.getConfig(), prefs.load()]);
    return config.goal_profile;
  } catch (error) {
    console.warn('Could not load the reference for this goal.', error);
    return null;
  }
}

export function recordingReferences(host: {
  changed(id: string | null): void;
  problem(title: string, detail: string): void;
}) {
  let goal: string | null = null;
  let current: string | null = null;

  function update() {
    const id = goal ? (prefs.get()?.reference_recordings?.[goal] ?? null) : null;
    if (id !== current) {
      current = id;
      host.changed(id);
    }
  }
  prefs.subscribe(update);

  function refresh(profile: string | null, sessions: SessionSummary[]) {
    goal = profile;
    update();
    // Deletion and re-analysis can change the reference in storage outside the prefs store.
    const ids = Object.values(prefs.get()?.reference_recordings ?? {});
    if (ids.some((id) => !sessions.some((s) => s.id === id)))
      void prefs
        .reload()
        .catch((error) => host.problem("Couldn't refresh references", errorMessage(error)));
  }

  function menu(id: string, name: string) {
    const more = iconButton('ellipsis', 'More actions for ' + name);
    more.setAttribute('aria-haspopup', 'dialog');
    more.addEventListener('click', () => {
      const profile = goal;
      if (!profile) {
        host.problem("Couldn't load your goal", 'Reload the page to set a reference.');
        return;
      }
      const value = current === id ? null : id;
      const sheet = openSheet({
        label: name,
        opener: more,
        content: [
          el('h2', { class: 'va-sheet__title', text: name }),
          button({
            label: value ? 'Set as reference' : 'Remove as reference',
            kind: 'secondary',
            onPress() {
              sheet.close();
              void prefs
                .patch({ reference_recordings: { [profile]: value } })
                .catch((error) => host.problem("Couldn't save the reference", errorMessage(error)));
            },
          }),
        ],
      });
    });
    return more;
  }

  function mark(row: HTMLElement, id: string) {
    const marker = row.querySelector('.va-row__reference');
    if (id !== current) marker?.remove();
    else if (!marker) {
      const tag = chip({ text: 'Reference' });
      tag.classList.add('va-row__reference');
      row.querySelector('.va-row__caption')?.append(tag);
    }
  }

  function pair(id: string, sessions: SessionSummary[]) {
    if (!current || current === id) return null;
    const reference = sessions.find((s) => s.id === current);
    if (!reference || reference.has_analysis === false) return null;
    return comparePair([id, current], sessions);
  }

  return { refresh, menu, mark, pair, current: () => current };
}
