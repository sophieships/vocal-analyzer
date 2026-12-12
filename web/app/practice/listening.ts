import type { AudioArtifact } from '../application/operations';
import { button } from '../components/button';
import { dateTimeLabel, exerciseName } from '../recordings-format';
import { setControlLocked } from '../shared/control-lock';
import { el } from '../shared/dom-helpers';
import { createMachine } from '../shared/machine';
import { preparePair, type Pair } from './listening-audio';
import type { PracticeState, PracticeUI } from './types';

type Trial =
  | { kind: 'offer' }
  | { kind: 'loading'; id: string }
  | { kind: 'listen'; pair: Pair; heard: number; playing?: number }
  | { kind: 'finished'; text: string };

type Event =
  | { start: string }
  | { ready: Pair }
  | { play: number }
  | { vote: string }
  | 'ended'
  | 'failed'
  | 'leave'
  | 'skip';

function step(state: Trial, event: Event): Trial {
  if (state.kind === 'finished') return state;
  if (event === 'leave' && state.kind === 'offer') return state;
  if (event === 'skip' || event === 'leave') return { kind: 'finished', text: '' };
  if (event === 'failed')
    return { kind: 'finished', text: 'Couldn’t play both clips. You can still rate your take.' };
  if (event === 'ended')
    return state.kind === 'listen' && state.playing != null
      ? { ...state, heard: state.heard | (1 << state.playing), playing: undefined }
      : state;
  if ('start' in event && state.kind === 'offer') return { kind: 'loading', id: event.start };
  if ('ready' in event && state.kind === 'loading')
    return { kind: 'listen', pair: event.ready, heard: 0 };
  if (state.kind === 'listen' && state.playing == null) {
    if ('play' in event) return { ...state, playing: event.play };
    if ('vote' in event && state.heard === 3) return { kind: 'finished', text: event.vote };
  }
  return state;
}

export function offerListening(
  ui: PracticeUI,
  records: PracticeState['practiceRecords'],
  current: AudioArtifact,
  reference: (id: string, signal: AbortSignal) => Promise<AudioArtifact>
) {
  const options = records
    .filter((r) => r.session_id)
    .map((r) =>
      el('option', {
        text: exerciseName(r.exercise) + ' · ' + dateTimeLabel(r.timestamp),
        attrs: { value: r.session_id },
      })
    );
  if (!options.length) return;
  const select = el('select', {
    class: 'sel',
    attrs: { 'aria-label': 'Personal reference take' },
    children: options,
  });
  const root = el('div', { class: 'va-listening' });
  const status = el('p', { class: 'va-caption', attrs: { role: 'status', tabindex: -1 } });
  const labels = ['Clip A', 'Clip B'];
  const ref = Math.random() < 0.5 ? 0 : 1;
  const action = (label: string, onPress: () => void) =>
    button({ label, kind: 'secondary', dense: true, onPress });
  const play = labels.map((label, index) =>
    action('Play ' + label, () => machine.dispatch({ play: index }))
  );
  const vote = [...labels, 'About the same'].map((label) =>
    action(label, () =>
      machine.dispatch({
        vote:
          'You chose “' +
          label +
          '”. ' +
          labels[ref] +
          ' was your reference. ' +
          labels[1 - ref] +
          ' was your new take.',
      })
    )
  );
  const skip = button({
    label: 'Skip comparison',
    kind: 'quiet',
    onPress: () => machine.dispatch('skip'),
  });
  const machine = createMachine<Trial, Event>({
    initial: { kind: 'offer' },
    step,
    scopes: (state) => (state.kind === 'loading' || state.kind === 'listen' ? ['audio'] : []),
    enter(state, _, { signal, dispatch }) {
      if (state.kind !== 'loading') return;
      let artifact: AudioArtifact | undefined;
      let pair: Pair | undefined;
      signal.onabort = () => {
        pair?.stop();
        artifact?.release();
      };
      void reference(state.id, signal)
        .then(async (saved) => {
          if (signal.aborted) return saved.release();
          artifact = saved;
          const clips = ref === 0 ? [saved, current] : [current, saved];
          pair = await preparePair(clips, signal);
          if (signal.aborted) pair.stop();
          else dispatch({ ready: pair });
        })
        .catch(() => dispatch('failed'));
    },
  });
  machine.subscribe((state) => {
    if (state.kind === 'loading') {
      const player = ui.recapPlayer;
      if (!player.audio.paused) player.audio.pause();
      player.root.hidden = true;
      ui.ratingBlock.style.display = 'none';
      status.textContent = 'Preparing clips…';
      root.replaceChildren(status, skip);
      status.focus();
    } else if (state.kind === 'listen') {
      const { pair, playing, heard } = state;
      for (const control of play) setControlLocked(control, playing != null);
      for (const control of vote) control.disabled = playing != null || heard !== 3;
      status.textContent =
        (pair.matched ? 'Levels matched. ' : 'Original levels. Volume may differ. ') +
        (playing == null
          ? 'Which clip sounded closer to your goal?'
          : 'Playing ' + labels[playing]);
      if (!heard && playing == null) {
        root.replaceChildren(status, ...play, ...vote, skip);
        play[0].focus();
      }
      if (playing != null)
        pair.play(
          playing,
          () => machine.dispatch('ended'),
          () => machine.dispatch('failed')
        );
    } else if (state.kind === 'finished') {
      ui.recapPlayer.root.hidden = false;
      ui.ratingBlock.style.display = '';
      status.textContent = state.text;
      root.replaceChildren(status);
      if (state.text) status.focus();
      else root.remove();
    }
  });
  root.append(
    select,
    action('Compare by ear', () => machine.dispatch({ start: select.value }))
  );
  ui.recapHeadline.append(root);
  return (event: 'leave' | 'skip' = 'skip') => machine.dispatch(event);
}
