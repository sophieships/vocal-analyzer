/*
 * The adaptive pitch target on Practice: the cents recap of a held-note take, the next take's
 * target it proposes (saved only when the take is saved), the first-use offer of a measured anchor,
 * the aside's target and anchor lines, and the way back to the anchor from recordings.
 */
import type { Contracts } from '../application/contracts';
import * as L from '../practice-logic';
import { prefs as P, type Preferences } from '../prefs';
import { el } from '../shared/dom-helpers';
import { STEPPING_KINDS, nextAnchor, offeredAnchor, roundAnchor, savedInitial, stepContext,
  type HoldReason, type StepContext, type TakeEvidence } from './adaptive-target';
import { centsRecapLines, centsSummary } from './cents-scoring';
import { registerPracticeModule, type PracticeHost } from './registry';
import type { TakeContext } from './take-context';
import type { Exercise, PracticeState } from './types';

type Override = NonNullable<Contracts['Preferences']['target_overrides']>[string];
type Outcome =
  | { kind: 'step'; hz: number; from: number; context: StepContext }
  | { kind: 'hold'; hz: number; reason: HoldReason; tolerance: number }
  | { kind: 'offer'; hz: number; from: number }
  | { kind: 'kept' | 'accepted' | 'changed' | 'none'; hz: number };

const hz = (value: number) => (Math.round(value * 10) % 10 ? roundAnchor(value).toFixed(1) : String(Math.round(value))) + ' Hz';
const stays = (value: number) => 'Next take: target stays at ' + hz(value);
const HOLD_TEXT: Record<HoldReason, (tolerance: number) => string> = {
  unusable: () => '; this take was too short or unclear to judge',
  inside: () => ', inside your goal band',
  spread: tolerance => '; moving it needs 4 in 5 scored frames within ±' + tolerance + ' cents',
  unsteady: () => '; moving it back needs 4 in 5 scored frames off on the same side',
  overshoot: () => '; your median sat past it, toward your goal band',
  edge: () => ', the edge of its range',
};
const SOURCE_TEXT: Record<string, string> = { default: 'Default anchor', history: 'Anchor from your recordings',
  assessment: 'Anchor from your assessment', saved: 'Saved practice anchor' };

let state: PracticeState;
let host: PracticeHost;
let evidence: TakeEvidence | null = null;
let firstAt: number | null = null;
let recap: { ctx: TakeContext; tolerance: number; outcome: Outcome; box: HTMLElement; shown: boolean } | null = null;
let saving = false;
/** The anchor the exercise list must carry before Start unlocks after a write; null means any unsaved anchor. */
let awaiting: { anchor: number | null } | null = null;
let retry: (() => void) | null = null;

const aside = el('div', { class: 'rule mt-5 pt-5', attrs: { hidden: '' } });
const targetLine = el('p', { class: 'font-600 mt-1' });
const anchorText = el('span');
const resetBtn = el('button', { class: 'reset-link', text: 'Use my recordings', attrs: { type: 'button' } });
const anchorLine = el('p', { class: 'text-xs text-fog2 mt-1.5', children: [anchorText, resetBtn] });
const statusText = el('span');
const retryBtn = el('button', { class: 'reset-link ml-2', text: 'Retry', attrs: { type: 'button', hidden: '' } });
const status = el('p', { class: 'text-xs mt-2', attrs: { role: 'status', tabindex: '-1' }, children: [statusText, retryBtn] });
aside.append(el('div', { class: 'set-label', text: "This exercise's target" }), targetLine, anchorLine, status);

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
  return state.take ? state.takeDefinition : state.exercisesById[state.exercise] ?? null;
}

function renderAside() {
  const def = shownDefinition();
  const anchor = state.take ? state.take.target.anchor_hz : state.libraryProfile?.pitch_anchor_hz ?? null;
  const source = (state.take ? state.take.target.anchor_source : state.libraryProfile?.pitch_anchor_source) ?? 'default';
  aside.hidden = !def || def.metric !== 'pitch_hz' || anchor === null;
  if (aside.hidden || anchor === null || !def) return;
  const value = def.targets[0]?.value;
  const steps = STEPPING_KINDS.includes(def.kind) && value !== undefined;
  targetLine.hidden = !steps;
  if (steps && def.tolerance_unit === 'cents') {
    const spread = 2 ** (def.tolerance / 1200);
    targetLine.textContent = hz(value) + ' ±' + def.tolerance + ' cents · about ' + Math.round(value / spread) + '–' + Math.round(value * spread) + ' Hz';
  } else if (steps) targetLine.textContent = hz(value) + ' ±' + def.tolerance + ' Hz';
  anchorText.textContent = (SOURCE_TEXT[source] ?? SOURCE_TEXT.default) + ' (' + hz(anchor) + ')' + (source === 'saved' && !state.running ? ' · ' : '');
  resetBtn.hidden = source !== 'saved' || state.running;
}

/** The goal band or the anchor moved after `ctx` froze them. */
function contextChanged(ctx: TakeContext) {
  const live = state.target, profile = state.libraryProfile, target = ctx.target;
  return (live?.low ?? null) !== target.goal_low_hz || (live?.high ?? null) !== target.goal_high_hz
    || !profile || roundAnchor(profile.pitch_anchor_hz) !== roundAnchor(target.anchor_hz ?? NaN);
}

function decide(ctx: TakeContext, def: Exercise, ev: TakeEvidence): Outcome {
  const anchor = ctx.target.anchor_hz, low = ctx.target.goal_low_hz, high = ctx.target.goal_high_hz;
  if (anchor === null || !STEPPING_KINDS.includes(def.kind)) return { kind: 'none', hz: anchor ?? 0 };
  if (contextChanged(ctx)) return { kind: 'changed', hz: anchor };
  if ((ctx.target.anchor_source ?? 'default') === 'default') {
    const offer = offeredAnchor(anchor, ev);
    return offer === null ? { kind: 'none', hz: anchor } : { kind: 'offer', hz: offer, from: anchor };
  }
  if (low === null || high === null) return { kind: 'none', hz: anchor };
  const initial = savedInitial(pitchOverride(P.get())?.step_context, ctx.target) ?? anchor;
  const decision = nextAnchor(anchor, initial, { low, high }, def.tolerance, ev);
  return decision.action === 'hold'
    ? { kind: 'hold', hz: anchor, reason: decision.reason, tolerance: def.tolerance }
    : { kind: 'step', hz: decision.nextHz, from: anchor, context: stepContext(initial, ctx.target) };
}

function outcomeNodes(outcome: Outcome): Node[] {
  const line = el('p', { attrs: { tabindex: '-1' } });
  const button = (text: string, onClick: () => void) =>
    el('button', { class: 'btn-ghost rounded-xl px-3 h-8 text-xs ml-2', text, attrs: { type: 'button' }, on: { click: onClick } });
  const replace = (next: Outcome) => { recap!.outcome = next; recap!.box.lastElementChild!.replaceWith(...outcomeNodes(next)); };
  switch (outcome.kind) {
    case 'step':
      line.textContent = 'Next take: target steps ' + (outcome.hz > outcome.from ? 'up' : 'down') + ' to ' + hz(outcome.hz) + ' when you save';
      line.append(button("Keep today's target", () => { replace({ kind: 'kept', hz: outcome.from }); recap!.box.querySelector<HTMLElement>('p:last-child')!.focus(); }));
      break;
    case 'hold': line.textContent = stays(outcome.hz) + HOLD_TEXT[outcome.reason](outcome.tolerance); break;
    case 'kept': line.textContent = stays(outcome.hz) + " (you kept today's target)"; break;
    case 'changed': line.textContent = 'Your goal band or anchor changed during this take, so the next target is not moved'; break;
    case 'accepted': line.textContent = 'Next take: target ' + hz(outcome.hz); break;
    case 'offer':
      line.textContent = 'Your pitch sat near ' + hz(outcome.hz) + ' in this take.';
      line.append(button('Use ' + hz(outcome.hz) + ' as my starting target', () => {
        replace({ kind: 'accepted', hz: outcome.hz });
        void write(outcome.hz, { initial_anchor_hz: outcome.hz, goal_fingerprint: recap!.ctx.target.goal_fingerprint,
          goal_low_hz: recap!.ctx.target.goal_low_hz!, goal_high_hz: recap!.ctx.target.goal_high_hz!, goal_direction: recap!.ctx.target.goal_direction });
      }), button('Keep the default ' + hz(outcome.from), () => replace({ kind: 'none', hz: outcome.from })));
      break;
    case 'none': return [el('span')];
  }
  return [line];
}

/** Turns a pending step or offer into the changed state, in place when the recap shows it. */
function markChanged() {
  if (!recap || (recap.outcome.kind !== 'step' && recap.outcome.kind !== 'offer')) return;
  recap.outcome = { kind: 'changed', hz: recap.ctx.target.anchor_hz ?? 0 };
  if (recap.shown) recap.box.lastElementChild!.replaceWith(...outcomeNodes(recap.outcome));
}

function renderRecap() {
  if (!recap || recap.shown) return;
  recap.shown = true;
  const lines = centsRecapLines(centsSummary(evidence!), recap.tolerance).map(text => el('p', { text }));
  recap.box.replaceChildren(...lines, ...outcomeNodes(recap.outcome));
}

/** Saves `anchor` (null: removes the anchor and its context, keeping the band), then reloads the exercise list. */
async function write(anchor: number | null, context: StepContext | null) {
  const prefs = P.get();
  const { anchor: _anchor, step_context: _context, ...band } = pitchOverride(prefs) ?? {};
  const override = anchor !== null ? { ...band, anchor: roundAnchor(anchor), step_context: JSON.stringify(context) }
    : band.low != null || band.high != null ? band : null;
  const optimistic = prefs && structuredClone(prefs);
  if (optimistic) optimistic.target_overrides = { ...optimistic.target_overrides, pitch: override! };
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
    say(anchor === null ? "Couldn't switch back to your recordings; your saved anchor stays."
      : "Couldn't save the next take's target" + (kept != null ? '; it stays at ' + hz(kept) + '.' : '.'),
    () => void write(anchor, context), anchor === null);
    return;
  }
  awaiting = { anchor: anchor === null ? null : roundAnchor(anchor) };
  saving = false;
  if (anchor === null && recap && recap.outcome.kind === 'step') recap.outcome = { kind: 'none', hz: recap.outcome.from };
  say(anchor === null ? 'Using the anchor from your recordings again.' : 'Next take: target ' + hz(anchor) + '.', null, anchor === null);
  await reload();
}

/** The exercise list carries the anchor the last write saved. */
function fresh() {
  const profile = state.libraryProfile;
  if (!awaiting || !state.exercisesLoaded || !profile) return !awaiting;
  return awaiting.anchor === null ? profile.pitch_anchor_source !== 'saved'
    : profile.pitch_anchor_source === 'saved' && roundAnchor(profile.pitch_anchor_hz) === awaiting.anchor;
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
    resetBtn.addEventListener('click', () => void write(null, null));
    retryBtn.addEventListener('click', () => retry?.());
    const numbers = slots.recapNumbers.closest('.recap-numbers');
    if (numbers) new MutationObserver(() => { if (!numbers.hasAttribute('inert')) renderRecap(); })
      .observe(numbers, { attributes: true, attributeFilter: ['inert'] });
    let band = JSON.stringify([pitchOverride(P.get())?.low, pitchOverride(P.get())?.high]);
    P.subscribe(prefs => {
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
    const cents = ctx?.score_method?.error_unit === 'cents' && state.takeDefinition?.metric === 'pitch_hz';
    evidence = cents ? { errors: [], within: 0, scoredMs: 0, intervalMs: 0, qualityFine: false } : null;
    firstAt = null;
    recap = null;
    renderAside();
  },
  onPacket(score, gated, frameS) {
    const tally = { scored: 0, within: 0 };
    if (!evidence || !score || !L.accumulateExerciseScore(tally, score, gated) || !Number.isFinite(score.error)) return;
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
    const durationS = ((state.stoppedAtMs || Date.now()) - state.startMs) / 1000;
    evidence.qualityFine = L.takeQuality({ durationS, voicedS: state.voicedS,
      clippingFraction: state.audioS > 0 ? state.clippedS / state.audioS : 0 }).kind === 'fine';
  },
  recapNodes(_summary, ctx) {
    const def = state.takeDefinition;
    if (!evidence || !ctx || !def) return {};
    const box = el('div', { class: 'text-sm mt-4 space-y-1' });
    recap = { ctx, tolerance: def.tolerance, outcome: decide(ctx, def, evidence), box, shown: false };
    return { numbers: [box] };
  },
  savePayload() {
    const summary = evidence && centsSummary(evidence);
    return summary ? { error_unit: 'cents', median_offset: summary.medianOffsetCents,
      offset_iqr: summary.offsetIqrCents, scored_seconds: summary.scoredMs / 1000 } : {};
  },
  onSaved() {
    const outcome = recap?.outcome;
    if (outcome?.kind === 'step') {
      if (contextChanged(recap!.ctx)) say('Your goal band or anchor changed during this take, so the next target is not moved.');
      else void write(outcome.hz, outcome.context);
    }
    recap = null;
  },
  onDiscard() { recap = null; },
  onReset() { evidence = recap ? evidence : null; renderAside(); },
});
