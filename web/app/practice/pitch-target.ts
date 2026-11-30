/*
 * The adaptive pitch target on Practice: the step results of a held-note take, the next take's
 * target it proposes (saved only when the take is saved), the first-use offer of a measured anchor,
 * the aside's target and anchor lines, and the way back to the anchor from recordings. The recap's
 * parts are the StepResults and TargetDecision components; this module decides what they say.
 */
import type { Contracts } from '../application/contracts';
import { button } from '../components/button';
import { stepResults } from '../components/step-results';
import { targetDecision, type TargetDecisionState } from '../components/target-decision';
import * as L from '../practice-logic';
import { prefs as P, type Preferences } from '../prefs';
import { el } from '../shared/dom-helpers';
import {
  STEPPING_KINDS,
  anchorHz as hz,
  anchorSource,
  nextAnchor,
  offeredAnchor,
  roundAnchor,
  savedInitial,
  stepContext,
  type HoldReason,
  type StepContext,
  type TakeEvidence,
} from './adaptive-target';
import { centsSummary } from './cents-scoring';
import { goalView } from './goal-bands';
import { bandValue } from './band-line';
import { registerPracticeModule, type PracticeHost } from './registry';
import type { TakeContext } from './take-context';
import type { Exercise, PracticeState } from './types';
import { stoppedAtMs, takeLive } from './take-machine';

type Override = NonNullable<Contracts['Preferences']['target_overrides']>[string];
type Outcome =
  | { kind: 'step'; hz: number; from: number; context: StepContext }
  | { kind: 'hold'; hz: number; reason: HoldReason; tolerance: number }
  | { kind: 'offer'; hz: number; from: number }
  | { kind: 'accepted' | 'declined' | 'changed' | 'none'; hz: number };

let state: PracticeState;
let host: PracticeHost;
let evidence: TakeEvidence | null = null;
let firstAt: number | null = null;
/** `keepable`: the take's context lets Save step the target, so Keep shows before the reveal whatever the outcome. */
let recap: {
  ctx: TakeContext;
  tolerance: number;
  outcome: Outcome;
  keepable: boolean;
  kept: boolean;
  shown: boolean;
} | null = null;
let saving = false;
/** The anchor the exercise list must carry before Start unlocks after a write; null means any unsaved anchor. */
let awaiting: { anchor: number | null } | null = null;
let retry: (() => void) | null = null;

const aside = el('div', { class: 'va-target-provenance', attrs: { hidden: '' } });
const targetLine = el('dd', { class: 'va-target-provenance__value' });
const anchorText = el('span');
const resetBtn = button({
  label: 'Use my recordings',
  kind: 'quiet',
  onPress: () => void write(null, null),
});
const anchorLine = el('dd', {
  class: 'va-target-provenance__anchor',
  children: [anchorText, resetBtn],
});
const statusText = el('span');
const retryBtn = button({ label: 'Retry', kind: 'quiet', onPress: () => retry?.() });
retryBtn.hidden = true;
const status = el('p', {
  class: 'va-target-provenance__status',
  attrs: { role: 'status', tabindex: '-1' },
  children: [statusText, retryBtn],
});
// The goal band beside the exercise's own target, so neither is read as the other (X04).
const goalLine = el('dd', { class: 'va-target-provenance__value' });
aside.append(
  el('dl', {
    class: 'va-target-provenance__list',
    children: [
      el('dt', { class: 'va-target-provenance__label', text: 'Your band' }),
      goalLine,
      el('dt', { class: 'va-target-provenance__label', text: "This exercise's target" }),
      targetLine,
      anchorLine,
    ],
  }),
  status
);

function say(text: string, again: (() => void) | null = null, focus = false) {
  statusText.textContent = text;
  retry = again;
  retryBtn.hidden = !again;
  if (focus) status.focus();
}

function pitchOverride(prefs: Preferences | null): Override | null {
  return prefs?.target_overrides?.pitch ?? null;
}

function shownDefinition(): Exercise | null {
  return state.take ? state.takeDefinition : (state.exercisesById[state.exercise] ?? null);
}

function renderAside() {
  const def = shownDefinition();
  const anchor = state.take
    ? state.take.target.anchor_hz
    : (state.libraryProfile?.pitch_anchor_hz ?? null);
  const source =
    (state.take ? state.take.target.anchor_source : state.libraryProfile?.pitch_anchor_source) ??
    'default';
  aside.hidden = !def || def.metric !== 'pitch_hz' || anchor === null;
  if (aside.hidden || anchor === null || !def) return;
  goalLine.textContent = bandValue(goalView(state));
  const value = def.targets[0]?.value;
  const steps = STEPPING_KINDS.includes(def.kind) && value !== undefined;
  targetLine.hidden = !steps;
  if (steps && def.tolerance_unit === 'cents') {
    const spread = 2 ** (def.tolerance / 1200);
    targetLine.textContent =
      hz(value) +
      ' ±' +
      def.tolerance +
      ' cents, about ' +
      Math.round(value / spread) +
      '–' +
      Math.round(value * spread) +
      ' Hz';
  } else if (steps) targetLine.textContent = hz(value) + ' ±' + def.tolerance + ' Hz';
  anchorText.textContent = anchorSource(source, anchor);
  resetBtn.hidden = source !== 'saved' || takeLive(state);
}

/** The goal band or the anchor moved after `ctx` froze them. */
function contextChanged(ctx: TakeContext) {
  const live = state.target,
    profile = state.libraryProfile,
    target = ctx.target;
  return (
    (live?.low ?? null) !== target.goal_low_hz ||
    (live?.high ?? null) !== target.goal_high_hz ||
    !profile ||
    roundAnchor(profile.pitch_anchor_hz) !== roundAnchor(target.anchor_hz ?? NaN)
  );
}

function decide(ctx: TakeContext, def: Exercise, ev: TakeEvidence): Outcome {
  const anchor = ctx.target.anchor_hz,
    low = ctx.target.goal_low_hz,
    high = ctx.target.goal_high_hz;
  if (anchor === null || !STEPPING_KINDS.includes(def.kind))
    return { kind: 'none', hz: anchor ?? 0 };
  if (contextChanged(ctx)) return { kind: 'changed', hz: anchor };
  if ((ctx.target.anchor_source ?? 'default') === 'default') {
    const offer = offeredAnchor(anchor, ev);
    return offer === null
      ? { kind: 'none', hz: anchor }
      : { kind: 'offer', hz: offer, from: anchor };
  }
  if (low === null || high === null) return { kind: 'none', hz: anchor };
  const initial = savedInitial(pitchOverride(P.get())?.step_context, ctx.target) ?? anchor;
  const decision = nextAnchor(anchor, initial, { low, high }, def.tolerance, ev);
  return decision.action === 'hold'
    ? { kind: 'hold', hz: anchor, reason: decision.reason, tolerance: def.tolerance }
    : {
        kind: 'step',
        hz: decision.nextHz,
        from: anchor,
        context: stepContext(initial, ctx.target),
      };
}

/** What the target decision says: before the reveal the same line for every outcome, after it the outcome. */
function decisionState(): TargetDecisionState | null {
  if (!recap) return null;
  const { outcome, kept, shown } = recap;
  if (!shown) return recap.keepable ? { kind: 'pending', kept } : null;
  if (kept && (outcome.kind === 'step' || outcome.kind === 'hold'))
    return { kind: 'kept', target: hz(recap.ctx.target.anchor_hz!) };
  switch (outcome.kind) {
    case 'step':
      return {
        kind: 'step',
        direction: outcome.hz > outcome.from ? 'up' : 'down',
        next: hz(outcome.hz),
      };
    case 'hold':
      return {
        kind: 'hold',
        target: hz(outcome.hz),
        reason: outcome.reason,
        tolerance: outcome.tolerance,
      };
    case 'offer':
      return { kind: 'offer', offered: hz(outcome.hz), current: hz(outcome.from) };
    case 'accepted':
    case 'declined':
      return { kind: outcome.kind, target: hz(outcome.hz) };
    case 'changed':
      return { kind: 'changed' };
    case 'none':
      return null;
  }
}
const showDecision = () => decision.show(decisionState());

const results = stepResults();
const decision = targetDecision({
  onKeep() {
    recap!.kept = true;
    showDecision();
  },
  // The offer's two buttons show only while the outcome is the offer.
  onAccept() {
    const { ctx, outcome } = recap!;
    if (outcome.kind !== 'offer') return;
    recap!.outcome = { kind: 'accepted', hz: outcome.hz };
    showDecision();
    void write(outcome.hz, {
      initial_anchor_hz: outcome.hz,
      goal_fingerprint: ctx.target.goal_fingerprint,
      goal_low_hz: ctx.target.goal_low_hz!,
      goal_high_hz: ctx.target.goal_high_hz!,
      goal_direction: ctx.target.goal_direction,
    });
  },
  onDecline() {
    const outcome = recap!.outcome;
    if (outcome.kind !== 'offer') return;
    recap!.outcome = { kind: 'declined', hz: outcome.from };
    showDecision();
  },
});

/** Turns a pending step or offer into the changed state, in place when the recap shows it. */
function markChanged() {
  if (!recap || (recap.outcome.kind !== 'step' && recap.outcome.kind !== 'offer')) return;
  recap.outcome = { kind: 'changed', hz: recap.ctx.target.anchor_hz ?? 0 };
  if (recap.shown) showDecision();
}

function renderRecap() {
  if (!recap || recap.shown) return;
  recap.shown = true;
  results.show([{ name: null, score: centsSummary(evidence!), toleranceCents: recap.tolerance }]);
  showDecision();
}

/** Saves `anchor` (null: removes the anchor and its context, keeping the band), then reloads the exercise list. */
async function write(anchor: number | null, context: StepContext | null) {
  const prefs = P.get();
  const { anchor: _anchor, step_context: _context, ...band } = pitchOverride(prefs) ?? {};
  const override =
    anchor !== null
      ? { ...band, anchor: roundAnchor(anchor), step_context: JSON.stringify(context) }
      : band.low != null || band.high != null
        ? band
        : null;
  const optimistic = prefs && structuredClone(prefs);
  if (optimistic)
    optimistic.target_overrides = { ...optimistic.target_overrides, pitch: override! };
  if (optimistic && !override) delete optimistic.target_overrides!.pitch;
  saving = true;
  host.syncTransport();
  try {
    await P.patch({ target_overrides: { pitch: override } }, optimistic);
  } catch (error) {
    console.warn('Practice pitch anchor failed to save', error);
    saving = false;
    host.syncTransport();
    const kept = state.libraryProfile?.pitch_anchor_hz;
    say(
      anchor === null
        ? "Couldn't switch back to your recordings; your saved anchor stays."
        : "Couldn't save the next take's target" +
            (kept != null ? '; it stays at ' + hz(kept) + '.' : '.'),
      () => void write(anchor, context),
      anchor === null
    );
    return;
  }
  awaiting = { anchor: anchor === null ? null : roundAnchor(anchor) };
  saving = false;
  if (anchor === null) markChanged();
  say(
    anchor === null
      ? 'Using the anchor from your recordings again.'
      : 'Next take: target ' + hz(anchor) + '.',
    null,
    anchor === null
  );
  await reload();
}

/** The exercise list carries the anchor the last write saved. */
function fresh() {
  const profile = state.libraryProfile;
  if (!awaiting || !state.exercisesLoaded || !profile) return !awaiting;
  return awaiting.anchor === null
    ? profile.pitch_anchor_source !== 'saved'
    : profile.pitch_anchor_source === 'saved' &&
        roundAnchor(profile.pitch_anchor_hz) === awaiting.anchor;
}

async function reload() {
  host.syncTransport();
  await host.reloadExercises(true);
  settle();
}

function settle() {
  if (!awaiting) return;
  if (fresh()) {
    awaiting = null;
    if (retry === reloadAgain) say('');
  } else say("The new target hasn't loaded yet, so Start waits for it.", reloadAgain);
  host.syncTransport();
  renderAside();
}
const reloadAgain = () => void reload();

registerPracticeModule({
  id: 'pitch-target',
  feature: 'The adaptive pitch target',
  build(slots, practiceState, practiceHost) {
    state = practiceState;
    host = practiceHost;
    slots.asideFooter.append(aside);
    let band = JSON.stringify([pitchOverride(P.get())?.low, pitchOverride(P.get())?.high]);
    P.subscribe((prefs) => {
      const next = JSON.stringify([pitchOverride(prefs)?.low, pitchOverride(prefs)?.high]);
      if (next !== band && recap?.outcome.kind === 'step') markChanged();
      band = next;
    });
  },
  onLibraryLoaded() {
    settle();
    renderAside();
    // A list deferred through the take (a recording deleted in another tab) can land after Stop.
    if (recap && contextChanged(recap.ctx)) markChanged();
  },
  onExerciseChange: renderAside,
  onTransportSync: renderAside,
  transportLocked: () => saving || !!awaiting,
  onTakeStart(ctx) {
    const cents =
      ctx?.score_method?.error_unit === 'cents' && state.takeDefinition?.metric === 'pitch_hz';
    evidence = cents
      ? { errors: [], within: 0, scoredMs: 0, intervalMs: 0, qualityFine: false }
      : null;
    firstAt = null;
    recap = null;
    renderAside();
  },
  onPacket(score, gated, frameS) {
    const tally = { scored: 0, within: 0 };
    if (
      !evidence ||
      !score ||
      !L.accumulateExerciseScore(tally, score, gated) ||
      !Number.isFinite(score.error)
    )
      return;
    evidence.errors.push(score.error!);
    evidence.within += tally.within;
    evidence.scoredMs += Math.round(frameS * 1000);
    firstAt ??= score.timestamp_s;
    evidence.intervalMs = Math.round((score.timestamp_s + frameS - firstAt) * 1000);
  },
  onTakeEnd() {
    if (!evidence) return;
    // A fresh list after the take shows whether its anchor still holds, e.g. after its source
    // recordings were deleted in another tab; onLibraryLoaded then cancels the pending step.
    void host.reloadExercises(true);
    const durationS = ((stoppedAtMs(state) ?? Date.now()) - state.startMs) / 1000;
    evidence.qualityFine =
      L.takeQuality({
        durationS,
        voicedS: state.voicedS,
        clippingFraction: state.audioS > 0 ? state.clippedS / state.audioS : 0,
      }).kind === 'fine';
  },
  recapNodes(_summary, ctx) {
    const def = state.takeDefinition;
    if (!evidence || !ctx || !def) return {};
    const target = ctx.target;
    const keepable =
      STEPPING_KINDS.includes(def.kind) &&
      target.anchor_hz !== null &&
      (target.anchor_source ?? 'default') !== 'default' &&
      target.goal_low_hz !== null &&
      target.goal_high_hz !== null;
    recap = {
      ctx,
      tolerance: def.tolerance,
      outcome: decide(ctx, def, evidence),
      keepable,
      kept: false,
      shown: false,
    };
    results.show([]);
    showDecision();
    return { numbers: [results.root], decision: [decision.root] };
  },
  savePayload() {
    const summary = evidence && centsSummary(evidence);
    return summary
      ? {
          error_unit: 'cents',
          median_offset: summary.medianOffsetCents,
          offset_iqr: summary.offsetIqrCents,
          scored_seconds: summary.scoredMs / 1000,
        }
      : {};
  },
  onSaved() {
    const outcome = recap?.outcome;
    if (outcome?.kind === 'step' && !recap!.kept) {
      if (contextChanged(recap!.ctx))
        say('Your band or anchor changed during this take, so the next target is not moved.');
      else void write(outcome.hz, outcome.context);
    }
    recap = null;
  },
  onReveal: renderRecap,
  onDiscard() {
    recap = null;
  },
  onReset() {
    evidence = recap ? evidence : null;
    renderAside();
  },
  onGoalBand() {
    renderAside();
  },
});
