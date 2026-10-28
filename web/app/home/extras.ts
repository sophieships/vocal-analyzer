/*
 * The Next card's plan and the goal profile's name and reference ranges, which Home loads beside
 * its recordings. Either may fail on its own: Home then shows no Next card, or names no profile.
 * The plan is read only once there is a recording, because the first visit shows no Next card.
 * Neither the first paint nor a refresh waits for them: the library read is shared with Practice,
 * which may be holding it while it asks for the runtime download.
 */
import type { Plan } from '../session-plan-logic';
import { loadProfileInfo, type ProfileInfo } from './headline';
import { loadPlan } from './next-card';

export interface HomeExtras {
  plan: Plan | null;
  profile: ProfileInfo | null;
}

/** Hands each extra to `show` as it arrives; `hasRecordings` settles once the recordings load. */
export function loadHomeExtras(
  hasRecordings: Promise<boolean>,
  show: <K extends keyof HomeExtras>(key: K, value: HomeExtras[K]) => void,
): void {
  hasRecordings
    .then(recorded => (recorded ? loadPlan() : null))
    .then(plan => show('plan', plan), warn);
  loadProfileInfo().then(profile => show('profile', profile), warn);
}

function warn(reason: unknown) {
  console.warn('Home: failed to load the plan or the profile', reason);
}
