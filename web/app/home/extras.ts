/*
 * The Next card's plan, which Home loads beside its recordings. If it fails, Home shows no Next
 * card. The plan is read only once there is a recording, because the first visit shows no Next
 * card. Neither the first paint nor a refresh waits for it: the library read is shared with
 * Practice, which may be holding it while it asks for the runtime download.
 */
import type { Plan } from '../session-plan-logic';
import { loadPlan } from './next-card';

export interface HomeExtras {
  plan: Plan | null;
}

/** Hands each extra to `show` as it arrives; `hasRecordings` settles once the recordings load. */
export function loadHomeExtras(
  hasRecordings: Promise<boolean>,
  show: <K extends keyof HomeExtras>(key: K, value: HomeExtras[K]) => void,
): void {
  hasRecordings
    .then(recorded => (recorded ? loadPlan() : null))
    .then(plan => show('plan', plan), warn);
}

function warn(reason: unknown) {
  console.warn('Home: failed to load the plan', reason);
}
