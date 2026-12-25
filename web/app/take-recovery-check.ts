// Shows the unsaved takes a check finds below the top rail, and says when the check fails.
import { notice } from './components/notice';
import { focusBeforeNoticeRemoval, placeSheetNotice } from './components/sheet';
import { setControlLocked } from './shared/control-lock';
import { el, errorMessage } from './shared/dom-helpers';

/** Checks for unsaved takes and builds their region, or null when there are none. */
type Check = () => Promise<HTMLElement | null>;

function underTopRail(region: HTMLElement) {
  document.querySelector('body > header')!.after(region);
  placeSheetNotice(region);
}

// Takes may be waiting that the page cannot name. This notice stays until a check succeeds; what
// replaces it takes the focus, unless the user has moved on.
function checkFailed(check: Check): HTMLElement {
  const status = el('p');
  const region = el('section', {
    class: 'va-app-notice',
    attrs: { 'aria-label': 'Unsaved recordings' },
    children: [
      notice({
        kind: 'warning',
        title: "Couldn't check for unsaved recordings",
        caption: 'Nothing was deleted.',
        body: status,
        actions: [{ label: 'Try again', onPress: () => void retry() }],
      }),
    ],
  });
  const again = region.querySelector('button')!;
  function dismiss() {
    focusBeforeNoticeRemoval(region);
    region.remove();
  }
  async function retry() {
    setControlLocked(again, true);
    status.textContent = '';
    try {
      const offers = await check();
      const next =
        offers ??
        notice({
          kind: 'finished',
          title: 'No unsaved recordings were found',
          actions: [{ label: 'Got it', kind: 'quiet', onPress: dismiss }],
        });
      // Safari does not focus a button that is clicked, which leaves the focus on the page.
      const active = document.activeElement;
      const hadFocus = !active || active === document.body || region.contains(active);
      if (offers) {
        region.remove();
        underTopRail(offers);
      } else {
        region.replaceChildren(next);
        placeSheetNotice(region);
      }
      if (!hadFocus) return;
      next.setAttribute('tabindex', '-1');
      next.focus();
    } catch (error) {
      console.error('Unsaved recordings could not be checked.', error);
      status.textContent =
        'The check failed again. Reload the page to check once more. ' + errorMessage(error);
      setControlLocked(again, false);
      placeSheetNotice(region);
    }
  }
  return region;
}

/** Shows what `check` finds, or a notice with Try again when it fails. */
export async function offerRecovery(check: Check): Promise<void> {
  try {
    const region = await check();
    if (region) underTopRail(region);
  } catch (error) {
    console.error('Unsaved recordings could not be checked.', error);
    underTopRail(checkFailed(check));
  }
}
