// The goal profile and band overrides the open reading was presented against. Settings changes
// them while the reading stays open beside the library, so showing the open reading again presents
// it again when they changed (app.ts applyRoute; saved reports use the current bands, ADR 0010).
// They are read before the report is fetched: this page's preferences change only once the store
// has the change, so the reading is never noted as newer than what presented it. A presentation
// that a newer load cancelled never notes its inputs, so the next check still finds them changed.
import { application } from '../application/bootstrap';
import { prefs } from '../prefs';

// null when they could not be read, which a check treats as changed.
let shown: Promise<string | null> | null = null;
// The last showing's `present`: a band saved after the person returned presents the reading again.
let again: (() => void) | null = null;

// The preferences are read once loaded: a reading opened at boot is noted before they arrive.
function inputs(): Promise<string> {
  return Promise.all([application.getConfig(), prefs.load()]).then(([config]) =>
    JSON.stringify([
      config.goal_profile ?? null,
      config.goal_set_at ?? null,
      prefs.get()?.target_overrides ?? null,
    ])
  );
}

function check(present: () => void) {
  const before = shown;
  if (!before) return;
  void Promise.all([before, inputs()]).then(
    ([was, now]) => {
      if (was !== now) present();
    },
    (error) => console.warn('Recordings: could not read the goal and bands', error)
  );
}

prefs.subscribe(() => {
  if (again) check(again);
});

/** What a reading fetched from now on is presented against; noteOpened takes it once it shows. */
export function presentedNow(): Promise<string | null> {
  return inputs().catch(() => null);
}

/** Notes what the reading that just opened was presented against. */
export function noteOpened(presented: Promise<string | null>) {
  shown = presented;
}

/**
 * Calls `present` when the goal or the bands changed since the open reading was presented, and
 * again after each later change to the preferences; `present` checks that the reading still shows.
 */
export function presentIfChanged(present: () => void) {
  again = present;
  check(present);
}
