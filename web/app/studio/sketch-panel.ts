import * as S from './sketch-logic';
import type { SketchParams, SketchSide } from './sketch-logic';
import { el, errorMessage } from '../shared/dom-helpers';
import { application } from '../application/bootstrap';
import { ApplicationError } from '../application/contracts';
import type { AnalysisReport } from '../application/contracts';
import type { AudioArtifact } from '../application/operations';
import { prefs as P, resonanceUnit } from '../prefs';
import { takeActivity } from '../take-activity';
import type { StudioReport } from './types';
/*
 * Studio's "Hear it" panel (#studio-sketch): one audio element that plays a
 * synthetic sketch of this take or of the target, chosen with an A/B control,
 * above the measured-versus-target rows (sketch-logic.ts). Each side is
 * synthesized on its first press and kept until the report changes.
 */

const SENTENCE = 'A synthetic sketch of your measurements, not your voice.';
const TAKE_BUSY = 'Stop the take first';
// The server could not sketch this side from the take or the targets.
const SIDE_UNAVAILABLE = 'sketch_unavailable';
// Synthesis is not installed here: a server without klattwerk, or a browser runtime without its render wheel.
const SYNTHESIS_ABSENT = new Set(['CAPABILITY_UNAVAILABLE', 'synthesis_unavailable']);

interface View {
  buttons: Record<SketchSide, HTMLButtonElement>;
  reason: HTMLElement;
  audio: HTMLAudioElement;
  body: HTMLTableSectionElement;
}

let report: { result: StudioReport; sessionId: string } | null = null;
let klattwerk = false;
let sketches: Partial<Record<SketchSide, SketchParams | null>> = {};
let artifacts: Partial<Record<SketchSide, AudioArtifact>> = {};
let selected: SketchSide | null = null;
let loading: SketchSide | null = null;
let generation = 0;
let view: View | null = null;
let onPlay: () => void = () => {};
let onStatus: (message: string, error: boolean) => void = () => {};

function host() { return document.getElementById('studio-sketch'); }

function model() {
  return S.sketchPanelModel({
    result: report!.result, sessionId: report!.sessionId, klattwerk,
    resonanceUnit: resonanceUnit(), sketches,
  });
}

function build(): View {
  const buttons = {} as Record<SketchSide, HTMLButtonElement>;
  for (const { side, label } of S.SKETCH_SIDES) {
    buttons[side] = el('button', {
      text: label,
      attrs: { type: 'button', 'aria-pressed': 'false' },
      on: { click: () => { void choose(side); } },
    });
  }
  const audio = el('audio', { class: 'w-full mt-4', attrs: { controls: '', preload: 'none' } });
  audio.addEventListener('play', () => onPlay());
  const reason = el('p', { class: 'text-xs text-fog2 mt-3', text: TAKE_BUSY, attrs: { hidden: '' } });
  const body = el('tbody');
  const heading = (text: string) => el('th', { class: 'py-1 pr-4 font-600', text, attrs: { scope: 'col' }, style: 'text-align:left' });
  host()!.appendChild(el('section', {
    class: 'rule pt-7 pb-6',
    attrs: { 'data-block': 'sketch', 'aria-labelledby': 'studio-sketch-heading' },
    children: [
      el('h2', { class: 'kicker mb-3', text: 'Hear it', attrs: { id: 'studio-sketch-heading' } }),
      el('p', { class: 'text-sm text-fog mb-4', text: SENTENCE }),
      el('div', {
        class: 'seg', attrs: { role: 'group', 'aria-label': 'Sketch to play' },
        children: S.SKETCH_SIDES.map(({ side }) => buttons[side]),
      }),
      reason,
      audio,
      el('table', { class: 'sketch-table w-full mt-4 text-xs border-collapse', children: [
        el('thead', { class: 'text-fog2', children: [el('tr', { children: [
          el('td'), heading('This take'), heading('Target'),
        ] })] }),
        body,
      ] }),
    ],
  }));
  return { buttons, reason, audio, body };
}

function update() {
  const target = host();
  if (!target || !report) return;
  const m = model();
  if (!m.available) {
    clearView();
    return;
  }
  target.classList.remove('hidden');
  if (!view) view = build();
  const busy = takeActivity.active();
  if (busy) view.audio.pause();
  for (const { side } of S.SKETCH_SIDES) {
    const button = view.buttons[side];
    button.hidden = !m.sides.includes(side);
    button.disabled = busy || loading !== null;
    button.classList.toggle('on', selected === side);
    button.setAttribute('aria-pressed', selected === side ? 'true' : 'false');
  }
  view.reason.hidden = !busy;
  view.audio.inert = busy;
  view.body.replaceChildren(...m.rows.map((row) => el('tr', {
    attrs: { 'data-row': row.key },
    children: [
      el('th', { class: 'py-1 pr-4 text-fog2', text: row.label, attrs: { scope: 'row' }, style: 'text-align:left' }),
      el('td', { class: 'py-1 pr-4 mono', text: row.take }),
      el('td', { class: 'py-1 mono', text: row.target }),
    ],
  })));
}

function play(side: SketchSide) {
  const artifact = artifacts[side];
  if (!view || !artifact || selected !== side || takeActivity.active()) return;
  if (view.audio.getAttribute('src') !== artifact.url) view.audio.src = artifact.url;
  // A rejected play (the press's user activation expired while the sketch
  // was synthesized) leaves the audio controls for the reader to press.
  view.audio.play().catch(() => {});
}

async function choose(side: SketchSide) {
  if (!report || loading || takeActivity.active()) return;
  const request = model().requests[side];
  if (!request) return;
  const previous = selected;
  selected = side;
  if (artifacts[side]) {
    update();
    play(side);
    return;
  }
  const token = generation;
  loading = side;
  update();
  try {
    const sketch = await application.synthesizeSketch(request);
    if (token !== generation) {
      sketch.audio.release();
      return;
    }
    artifacts[side] = sketch.audio;
    sketches[side] = sketch.params;
  } catch (error) {
    if (token !== generation) return;
    const code = error instanceof ApplicationError ? error.code : null;
    if (code === SIDE_UNAVAILABLE) sketches[side] = null;
    else if (code && SYNTHESIS_ABSENT.has(code)) klattwerk = false;
    else onStatus('The sketch could not be made: ' + errorMessage(error), true);
    selected = previous;
  } finally {
    if (token === generation) loading = null;
  }
  update();
  play(side);
}

function clearView() {
  if (view) {
    view.audio.pause();
    view.audio.removeAttribute('src');
  }
  view = null;
  const target = host();
  if (target) {
    target.replaceChildren();
    target.classList.add('hidden');
  }
}

/** Removes the panel and frees the sketches synthesized for the report it showed. */
export function clearSketchPanel() {
  generation += 1;
  clearView();
  for (const artifact of Object.values(artifacts)) artifact?.release();
  artifacts = {};
  sketches = {};
  selected = null;
  loading = null;
  report = null;
}

/** Shows the panel for `sessionId`'s report when this install can synthesize. */
export async function showSketchPanel(result: AnalysisReport, sessionId: string) {
  clearSketchPanel();
  report = { result: result as StudioReport, sessionId };
  const token = generation;
  let config;
  try {
    config = await application.getConfig();
  } catch (error) {
    console.warn('Studio could not read the synthesis capability; the Hear it panel is hidden.', error);
    return;
  }
  if (token !== generation) return;
  klattwerk = config.capabilities.synthesis?.klattwerk === true;
  update();
}

function pauseSketch() { view?.audio.pause(); }

P.subscribe(() => { if (view) update(); });
takeActivity.subscribe(() => { if (view) update(); });

export const sketchPanel = {
  show: showSketchPanel,
  clear: clearSketchPanel,
  pause: pauseSketch,
  setHandlers(handlers: { onPlay: () => void; onStatus: (message: string, error: boolean) => void }) {
    onPlay = handlers.onPlay;
    onStatus = handlers.onStatus;
  },
};
