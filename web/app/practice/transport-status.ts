/*
 * What the transport's left and right ends say in each state (PRACTICE.md decision 8; the 29 Oct
 * transport frames): Ready, Starting, Ready when you are, the clock once the voice starts,
 * Finishing, the recap's take and "Not saved yet.", Microphone blocked and No microphone. Phones say
 * less: the left caption at rest is the microphone's name, and the right end keeps only the Settings
 * button.
 */
import { phoneLayout } from '../phone-layout';
import { clock, exerciseName } from '../recordings-format';
import { savedAnalysisPending } from './saved-analysis';
import type { PracticeSurface } from './surface';
import { takeKind } from './take-machine';
import type { Recap } from './types';

/** The open recap's caption. */
export const NOT_SAVED = 'Not saved yet.';

/** The finished take as the recap names it: "Pitch glide take, 1:24". */
export const takeLine = (recap: Pick<Recap, 'exerciseTitle' | 'duration'>) =>
  exerciseName(recap.exerciseTitle) + ' take, ' + (clock(recap.duration) ?? '0:00');

// The recap is being written (take-finish.ts sets the ending display for that time).
const finishing = (surface: PracticeSurface) =>
  takeKind(surface.state) === 'recap' && surface.run.endingFeedback !== null;

// The left end's title and caption per state; null leaves what shows (the clock, Finishing).
function lead(surface: PracticeSurface, phone: boolean): [string, string] | null {
  const { state, ui } = surface;
  const problem = ui.main.dataset.micProblem;
  const kind = takeKind(state);
  if (finishing(surface)) return null;
  if (kind === 'running' || kind === 'stopping') {
    if (state.voiceStartMs) return null;
    return phone
      ? ['0:00', 'Ready when you are']
      : ['Ready when you are', 'The clock starts when you speak.'];
  }
  if (kind === 'starting') return ['Starting', 'Requesting microphone…'];
  if (kind === 'recap' && state.lastSummary) return [takeLine(state.lastSummary), NOT_SAVED];
  if (savedAnalysisPending()) return ['Take saved', ''];
  if (problem === 'denied')
    return phone
      ? ['Blocked', 'Allow the microphone.']
      : ['Microphone blocked', 'Allow it in your browser, then try again.'];
  if (problem === 'missing') return ['No microphone', 'Connect one, then try again.'];
  return ['Ready', phone ? (surface.microphone.name() ?? 'Press Start.') : 'Press Start or Space.'];
}

// Whether each transport last showed the end of a take (Finishing, a recap): the message that
// end leaves, "Saved to your practice log." or "Stopped.", stays into Ready.
const ending = new WeakMap<object, boolean>();

export function syncTransportStatus(surface: PracticeSurface) {
  const { state, ui } = surface;
  const phone = !!phoneLayout?.matches;
  const kind = takeKind(state),
    live = kind === 'running' || kind === 'stopping';
  const next = lead(surface, phone);
  if (next) ui.transport.setLead(next[0], next[1], ending.get(ui.transport) === true);
  else if (kind === 'stopping' || finishing(surface)) ui.transport.setCaption('Finishing…');
  ending.set(ui.transport, kind === 'recap');
  const idle = (kind === 'idle' || kind === 'closed') && !ui.main.dataset.micProblem;
  ui.transport.setRight({
    device: idle && !phone ? surface.microphone.name() : null,
    word: live ? (state.voiceStartMs ? 'Recording' : 'Listening') : null,
  });
  if (!live) ui.transport.setLevel(idle ? surface.microphone.level() : null);
}
