import type { AnalysisSettings, Contracts } from './contracts';
import type { BrowserStore } from '../storage/store';

// The unchosen default before tracking only, kept for people whose recordings were shown against it.
const LEGACY_GOAL_PROFILE = 'feminine_reference';

/**
 * Decides, once, which profile a person who never chose a goal starts on, as the server's
 * `settle_unchosen_goal_profile` does. Feminine was the old unchosen default, so someone with
 * saved recordings or practice keeps it, marked `legacy_default` so Recordings asks them to choose.
 * Someone with none starts on tracking only, marked `tracking_default` so their first recording
 * does not make them legacy on the next read. A config saved before `goal_profile_chosen`
 * existed keeps legacy provenance when it holds the old feminine default. `unchosen` is the
 * catalog's config for someone who never chose.
 */
export async function settleUnchosenGoalProfile(
  store: BrowserStore,
  unchosen: Contracts['AppConfig']
): Promise<Partial<Contracts['AppConfig']> | null> {
  const stored = await store.getSetting<Contracts['AppConfig']>('app-config');
  const chosen =
    stored == null
      ? false
      : (stored.goal_profile_chosen ?? stored.goal_profile !== LEGACY_GOAL_PROFILE);
  if (chosen && stored?.goal_set_at != null) return { ...stored, goal_profile_chosen: true };
  if (!chosen && stored?.goal_profile_origin != null) return stored;
  const settled = chosen
    ? { ...stored, goal_profile_chosen: true, goal_set_at: Date.now() / 1000 }
    : await initialGoal(store, unchosen, stored);
  // A save that landed after the read above wins; settle again from the row it wrote. Both values
  // are reads of the same row, which keeps its key order, so their JSON matches while it is unchanged.
  let unchanged = false;
  await store.updateSetting<Partial<Contracts['AppConfig']>>('app-config', (current) => {
    unchanged = JSON.stringify(current) === JSON.stringify(stored);
    return unchanged ? settled : (current ?? settled);
  });
  return unchanged ? settled : settleUnchosenGoalProfile(store, unchosen);
}

async function initialGoal(
  store: BrowserStore,
  unchosen: Contracts['AppConfig'],
  stored?: Contracts['AppConfig'] | null
) {
  const legacy =
    (stored?.goal_profile === LEGACY_GOAL_PROFILE && stored.goal_profile_chosen == null) ||
    (await store.listSessionIds()).length > 0 ||
    (await store.listPracticeRecords()).length > 0;
  const goal = (legacy ? LEGACY_GOAL_PROFILE : unchosen.goal_profile) as NonNullable<
    AnalysisSettings['goal_profile']
  >;
  const origin: Contracts['AppConfig']['goal_profile_origin'] = legacy
    ? 'legacy_default'
    : 'tracking_default';
  return {
    ...structuredClone(unchosen),
    ...stored,
    goal_profile: goal,
    goal_profile_chosen: legacy,
    goal_set_at: legacy ? Date.now() / 1000 : null,
    goal_profile_origin: origin,
    analysis_settings: {
      ...(stored?.analysis_settings ?? unchosen.analysis_settings),
      goal_profile: goal,
    },
  };
}
