// Saving one Settings control (SETTINGS.md "Save model"): the change shows at once, its status
// sits beside the control, and a failed save puts the control back and says what is in effect.
import * as authApi from './shared/auth-fetch';
import { application } from './application/bootstrap';
import { ApplicationError } from './application/contracts';
import type { SaveStatus } from './components/save-status';
import { prefs, type PreferencesPatch } from './prefs';

export interface Change {
  /** Shows the new value. */
  apply(): void;
  save(): Promise<unknown>;
  /** Shows the value the stores still hold. */
  revert(): void;
  /** What is still in effect after a failed save, as a sentence. */
  inEffect(): string;
}

// The newest change per status; an older change that settles later leaves the control alone.
const latest = new WeakMap<SaveStatus, Change>();

export function saveChange(status: SaveStatus, change: Change): Promise<void> {
  latest.set(status, change);
  change.apply();
  status.saving();
  return change.save().then(() => {
    if (latest.get(status) === change) status.saved();
  }, (error: unknown) => {
    console.warn('Settings save failed', error);
    if (latest.get(status) !== change) return;
    change.revert();
    const refused = authApi.authErrorMessage(error instanceof ApplicationError ? error.status : undefined);
    status.failed(refused || change.inEffect(), () => { void saveChange(status, change); });
  });
}

/**
 * Patches the preferences. A patch names only the fields it changes, and the store merges per
 * field, so after another tab's write is refused as a conflict it is sent again on the newer
 * preferences.
 */
export function patchPreferences(body: PreferencesPatch) {
  return prefs.patch(body).catch((error: unknown) => {
    if (!(error instanceof ApplicationError && error.code === 'PREFERENCES_CONFLICT')) throw error;
    return prefs.reload().then(() => prefs.patch(body));
  });
}

/** Saves the goal profile, which also marks it chosen: Settings' profile radio and first run both save through here. */
export function saveGoalProfile(key: string) {
  return application.updateConfig({ goal_profile: key });
}
