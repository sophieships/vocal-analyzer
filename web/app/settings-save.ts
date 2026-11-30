// Saving one Settings control (SETTINGS.md "Save model"): the change shows at once, its status
// sits beside the control, and a failed save puts the control back and says what is in effect.
import * as authApi from './shared/auth-fetch';
import { application } from './application/bootstrap';
import { ApplicationError } from './application/contracts';
import type { SaveStatus } from './components/save-status';
import { prefs, type PreferencesPatch } from './prefs';

export interface Change<T> {
  /** The value this change saves. */
  value: T;
  /** Reads the value the control shows. */
  read(): T;
  /** Shows a value: the change's own at once, the saved one after a failed save. */
  show(value: T): void;
  save(): Promise<unknown>;
  /** What is still in effect after a failed save, given the saved value, as a sentence. */
  inEffect(saved: T): string;
}

// Per status: the newest change, whether it is still in flight, and the value the stores hold. An
// older change that settles later leaves the control alone, and a failed one puts back the saved
// value, which changes only on a successful save and on a load.
interface Latest {
  pending: boolean;
  saved: unknown;
}
const latest = new WeakMap<SaveStatus, Latest>();

export function saveChange<T>(status: SaveStatus, change: Change<T>): Promise<void> {
  const before = latest.get(status);
  // With no save in flight the control shows the saved value.
  const entry: Latest = { pending: true, saved: before?.pending ? before.saved : change.read() };
  latest.set(status, entry);
  const current = () => latest.get(status)!;
  change.show(change.value);
  status.saving();
  return change.save().then(
    () => {
      current().saved = change.value;
      if (current() !== entry) return;
      entry.pending = false;
      status.saved();
    },
    (error: unknown) => {
      console.warn('Settings save failed', error);
      if (current() !== entry) return;
      entry.pending = false;
      change.show(entry.saved as T);
      const refused = authApi.authErrorMessage(
        error instanceof ApplicationError ? error.status : undefined
      );
      status.failed(refused || change.inEffect(entry.saved as T), () => {
        void saveChange(status, change);
      });
    }
  );
}

/**
 * Records a value a load read from the stores. Returns whether the control may show it, which it
 * may not while a save on it is in flight: that save shows its own value and then its outcome.
 */
export function loadedValue(status: SaveStatus, value: unknown): boolean {
  const entry = latest.get(status);
  if (!entry?.pending) return true;
  entry.saved = value;
  return false;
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
