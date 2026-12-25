import { segmented } from '../../../app/components/segmented';
import { el, setText } from '../../../app/shared/dom-helpers';
import { type Clip, cut, durationS, medianHz, type PitchPoint, pitchOf } from '../kit/audio';
import * as model from './model';
import {
  actions,
  caption,
  card,
  currentView,
  heading,
  hear,
  primary,
  quiet,
  screen,
  status,
  text,
} from './ui';

/** Optional: the person says how their first words sounded, and only then sees the pitch. */
export async function judge(clip: Clip, back: () => void) {
  const from = currentView();
  const points = await pitchOf(clip).catch(() => null);
  if (from !== currentView()) return;
  const start = model.voiceStart(points ?? []);
  const split = start + model.OPENING_S;
  let judgment: model.Judgment | undefined;
  const problem = status();
  screen(
    card(
      heading('Did your first words sound like the rest?'),
      text('Go from memory, or listen first. This is for your own curiosity and is not kept.'),
      durationS(clip) > split
        ? actions(
            hear('Hear the opening', cut(clip, start, split)),
            hear('Hear the rest', cut(clip, split, durationS(clip)))
          )
        : null,
      segmented<model.Judgment | ''>({
        label: 'How your first words sounded',
        options: [
          { value: 'like', label: 'Alike' },
          { value: 'different', label: 'Different' },
          { value: 'unsure', label: 'Not sure' },
        ],
        value: '',
        onChange: (value) => {
          judgment = value || undefined;
          setText(problem, '');
        },
      }),
      problem,
      actions(
        primary('See the pitch', () => {
          if (judgment) beside(judgment, points, start, split, back);
          else setText(problem, 'Choose one first, or go back.');
        }),
        quiet('Back', back)
      )
    )
  );
}

const JUDGED = {
  like: 'You said your first words were like the rest.',
  different: 'You said your first words were different from the rest.',
  unsure: 'You said it was hard to tell.',
};

function beside(
  judgment: model.Judgment,
  points: PitchPoint[] | null,
  start: number,
  split: number,
  back: () => void
) {
  const lastVoiceS = points?.filter((point) => point.hz !== null).at(-1)?.timeS ?? 0;
  const long = lastVoiceS - split >= 0.5;
  const opening = points && medianHz(points, start, split);
  const rest = points && medianHz(points, split);
  const cell = (label: string, value: number | null) =>
    el('div', {
      children: [
        el('dt', { class: 'va-caption', text: label }),
        el('dd', {
          text: value === null ? 'Not enough voice to measure' : Math.round(value) + ' Hz',
          class: value === null ? 'lt-none' : '',
        }),
      ],
    });
  screen(
    card(
      heading('Your ear, then the pitch'),
      text(JUDGED[judgment]),
      ...(points
        ? [
            el('dl', {
              class: 'lt-pitch',
              children: long
                ? [cell('First 3 seconds', opening), cell('The rest', rest)]
                : [cell('Your whole answer', medianHz(points))],
            }),
            text(
              long
                ? model.pitchSentence(opening, rest)
                : 'The answer was too short to set its opening beside the rest.'
            ),
          ]
        : [text('The pitch could not be measured this time. Your answer is not affected.')]),
      caption(
        'Pitch moves all the time in speech, so one difference in one answer means little. It cannot tell why it moved, or how you sounded to anyone. If it disagrees with your ear, both can be right.'
      ),
      actions(primary('Back to your answers', back))
    )
  );
}
