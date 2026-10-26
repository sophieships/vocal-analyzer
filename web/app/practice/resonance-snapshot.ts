/*
 * The live snapshot reference on the resonance gauge: a value from the current live estimator,
 * frozen from the gauge (its rolling median and how much the reading varied) or pinned from a saved
 * take, with the vowel, chain step and pitch it was read at. It is neutral: no verdict colour, no
 * goal band, no score. The live reading moves with pitch as well as resonance, so the reference
 * names its task and the panel asks for the same vowel at a similar pitch.
 *
 * Pin takes the newest saved take from the current estimator whose vowel and step match the task
 * now; another task's take can be pinned only as a labelled exploration. The reference lasts for
 * this page load and is never stored; eligibility reads canonical Hz, whatever unit the gauge shows.
 */
import { live_resonance_estimator } from '../application/catalog.json';
import { prefs as P } from '../prefs';
import { dateLabel } from '../recordings-format';
import { el, setAttr, setText, svgEl } from '../shared/dom-helpers';
import { currentChain } from './chain-position';
import { announcement, caption, pinChoices, sameTask, shape, taskOf, taskText,
  type Reference, type SavedTake, type Task, type ValueFormat } from './snapshot-reference';
import { registerPracticeModule } from './registry';
import type { Gauge, PracticeState } from './types';

let state: PracticeState;
let reference: Reference = { source: 'none' };
let records: readonly SavedTake[] = [];
let gauge: Gauge | null = null;
let cached: { records: readonly SavedTake[]; key: string; choices: ReturnType<typeof pinChoices> } | null = null;
const arc = svgEl('path', { class: 'ring-snapshot', d: '', 'aria-hidden': 'true' });
const tick = svgEl('line', { class: 'ring-snapshot-tick', 'aria-hidden': 'true' });
const control = (text: string, onClick: () => void) => el('button', { class: 'btn-ghost rounded-lg px-3 h-8 text-xs',
  text, attrs: { type: 'button' }, on: { click: onClick } });
const takeBtn = control('Snapshot', () => setReference(live()));
const pinBtn = control('Pin matching take', () => setReference(pinned('saved')));
const exploreBtn = control('Pin another take (exploration)', () => setReference(pinned('exploration')));
const clearBtn = control('Clear', () => setReference(reference.source === 'none' ? null : { source: 'none' }));
const captionText = el('p', { class: 'snapshot-caption mono text-xs text-fog2 mt-2 text-center min-h-5' });
const reasonText = el('p', { class: 'text-xs text-fog2 mt-1 text-center' });
const announcer = el('p', { class: 'sr-only', attrs: { 'aria-live': 'polite' } });
const panel = el('div', { class: 'snapshot-controls mt-3 w-full', children: [
  el('div', { class: 'flex flex-wrap items-center justify-center gap-2', children: [takeBtn, pinBtn, exploreBtn, clearBtn] }),
  captionText, reasonText,
  el('p', { class: 'text-xs text-fog2 mt-1 text-center leading-relaxed',
    text: 'Experimental reading: compare the same vowel at a similar pitch. The grey arc shows how much the reading varied.' }),
  announcer,
] });

function task(): Task {
  const chain = currentChain(state);
  return { vowel: chain?.vowel ?? null, step: chain?.step ?? null };
}

function live(): Reference | null {
  const view = state.running ? state.live?.dispView : null;
  if (!view?.stable || view.value === null) return null;
  return { source: 'live', median: view.value, lo: view.lo, hi: view.hi, task: task(), pitchHz: state.live?.centerView.value ?? null };
}

/** Pin's choices for the task now, recomputed only when the records or the task change (sync runs per frame). */
function choices() {
  const now = task(), key = taskText(now);
  if (cached?.records !== records || cached.key !== key) cached = { records, key, choices: pinChoices(records, live_resonance_estimator, now) };
  return cached.choices;
}

function pinned(source: 'saved' | 'exploration'): Reference | null {
  const { matched, other } = choices();
  const record = source === 'saved' ? matched : other;
  return record && { source, median: record.median_dispersion_hz!, recordId: record.id,
    takenAt: record.timestamp ? dateLabel(record.timestamp) : null, task: taskOf(record) };
}

function setReference(next: Reference | null) {
  if (!next || !gauge) return;
  reference = next;
  announcer.textContent = announcement(reference, gauge.format as ValueFormat);
  sync();
}

function sync() {
  if (!gauge) return;
  const drawn = shape(reference, gauge.ang, gauge.geometry);
  setAttr(arc, 'd', drawn?.arc ?? '');
  setAttr(arc, 'visibility', drawn?.arc ? 'visible' : 'hidden');
  for (const [name, at] of Object.entries(drawn?.tick ?? {})) setAttr(tick, name, at);
  setAttr(tick, 'visibility', drawn ? 'visible' : 'hidden');
  setText(captionText, caption(reference, gauge.format as ValueFormat));
  const { matched, other, reason } = choices();
  // sync runs on every live repaint, so each property is written only when it changes.
  ([[takeBtn, !live()], [pinBtn, !matched], [exploreBtn, !other], [clearBtn, reference.source === 'none']] as const)
    .forEach(([node, off]) => { if (node.disabled !== off) node.disabled = off; });
  setText(reasonText, reason);
}

registerPracticeModule({
  id: 'resonance-snapshot',
  feature: 'The live snapshot reference',
  build(_slots, practiceState) {
    state = practiceState;
    P.subscribe(() => sync());
  },
  onGaugeBuilt(built, def) {
    if (def.key !== 'formant_dispersion') return;
    gauge = built;
    built.svg.insertBefore(arc, built.uncertainty);
    built.svg.insertBefore(tick, built.uncertainty);
    built.root.append(panel);
    sync();
  },
  onRecordsLoaded(list) { records = list; sync(); },
  onTakeStart(ctx) {
    if (ctx && reference.source === 'saved' && sameTask(reference.task, task())) ctx.snapshot_source_record_id = reference.recordId;
    sync();
  },
  onRenderLive: () => sync(),
  onExerciseChange: () => sync(),
  onTransportSync: () => sync(),
  onReset: () => sync(),
});
