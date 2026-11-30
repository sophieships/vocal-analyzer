import { el } from '../shared/dom-helpers';

/** One step's cents-scored frames. */
export interface StepScore {
  medianOffsetCents: number;
  offsetIqrCents: number;
  scoredMs: number;
  percentWithin: number;
}
export interface StepResult {
  /** The step's name when the take has more than one step; null for a one-step take. */
  name: string | null;
  /** Null when no frame of the step was scored. */
  score: StepScore | null;
  toleranceCents: number;
}

/** Within this many cents of the target, the median reads as centered. */
const CENTERED_WORDING_CENTS = 15;

function semitones(cents: number) {
  const halves = Math.round(cents / 50) / 2;
  if (halves < 0.5) return 'less than half a semitone';
  if (halves === 0.5) return 'about half a semitone';
  return 'about ' + halves + (halves === 1 ? ' semitone' : ' semitones');
}

function offsetText(medianCents: number) {
  const size = Math.abs(medianCents);
  if (size <= CENTERED_WORDING_CENTS)
    return 'Median centered (within ' + CENTERED_WORDING_CENTS + ' cents)';
  return (
    'Median ' +
    Math.round(size) +
    ' cents ' +
    (medianCents < 0 ? 'below' : 'above') +
    ' target, ' +
    semitones(size)
  );
}

function lines({ score, toleranceCents }: StepResult) {
  if (!score) return ['No voiced frames were scored'];
  const tenths = Math.round(score.scoredMs / 100) / 10;
  return [
    offsetText(score.medianOffsetCents),
    'Middle half of offsets spans ' + Math.round(score.offsetIqrCents) + ' cents',
    score.percentWithin + '% within ±' + toleranceCents + ' cents of the target',
    'Scored ' +
      (tenths < 10 ? tenths.toFixed(1) : Math.round(tenths)) +
      ' s of clear voicing; silence and uncertain frames are left out',
  ];
}

// StepResults: each step of a cents-scored take, as where its frames sat against the target (the
// median offset), how widely they spread, how many sat within tolerance and how much voicing that
// rests on. A centered median says nothing about success on its own, so the four always show together.
export function stepResults() {
  const root = el('div', { class: 'va-step-results' });
  return {
    root,
    show(steps: StepResult[]) {
      root.replaceChildren(
        ...steps.map((step) =>
          el('div', {
            class: 'va-step-results__step',
            children: [
              step.name ? el('h3', { class: 'va-step-results__name', text: step.name }) : null,
              ...lines(step).map((text) => el('p', { class: 'va-step-results__line', text })),
            ],
          })
        )
      );
    },
  };
}
