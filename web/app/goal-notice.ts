import { application } from './application/bootstrap';
import { notice } from './components/notice';
import { placeSheetNotice } from './components/sheet';
import { setControlLocked } from './shared/control-lock';
import { el, errorMessage } from './shared/dom-helpers';

// Someone who never chose a goal but had recordings when tracking only became the unchosen
// default keeps the feminine reference, marked legacy_default. Recordings asks them, above the
// list, to keep it or choose; either answer clears the marker.
export function showLegacyGoalNotice(host: HTMLElement, before: Element | null) {
  application.getConfig().then(
    function (config) {
      const existing = host.ownerDocument.getElementById('goal-notice');
      if (config.goal_profile_origin !== 'legacy_default') {
        if (existing) existing.remove();
        return;
      }
      if (existing) return;
      const status = el('p', { class: 'va-caption', attrs: { role: 'status' } });
      const slot = el('div', { attrs: { id: 'goal-notice' } });
      const card = notice({
        kind: 'warning',
        title: 'Your recordings are shown against the feminine reference, the old default.',
        caption: 'Keep it or choose a goal.',
        body: status,
        actions: [
          { label: 'Keep the feminine reference', kind: 'secondary', onPress: keep },
          {
            label: 'Choose a goal',
            kind: 'quiet',
            onPress: function () {
              window.location.hash = 'settings';
            },
          },
        ],
      });
      const keepButton = card.querySelector<HTMLButtonElement>('button');
      function keep() {
        if (keepButton) setControlLocked(keepButton, true);
        application.updateConfig({ goal_profile: 'feminine_reference' }).then(
          function () {
            slot.remove();
          },
          function (err) {
            if (keepButton) setControlLocked(keepButton, false);
            status.textContent = "Couldn't save your goal: " + errorMessage(err);
          }
        );
      }
      slot.append(card);
      host.insertBefore(slot, before);
      placeSheetNotice(slot);
    },
    function (err) {
      console.warn('Recordings: failed to load config', err);
    }
  );
}
