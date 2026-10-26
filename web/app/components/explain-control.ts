import { el } from '../shared/dom-helpers';
import { icon } from './icons';

interface ExplainControlProps {
  /** The metric as said in a sentence, e.g. "pitch"; the control is named "Explain pitch". */
  metric: string;
  /** Shows the word "Explain" beside the circle, where there is room. */
  word?: boolean;
  /** Opens the Explain sheet; focus returns to `opener` when it closes. */
  onPress(opener: HTMLButtonElement): void;
}

// Explain control: a 28 px "?" circle with a 44 px hit area; never a hover tooltip or a title.
// Event: onPress(opener).
export function explainControl(props: ExplainControlProps): HTMLButtonElement {
  const node: HTMLButtonElement = el('button', {
    class: 'va-explain' + (props.word ? ' va-explain--word' : ''),
    attrs: { type: 'button', 'aria-label': 'Explain ' + props.metric },
    on: { click: () => props.onPress(node) },
    children: [icon('circle-help', 20), props.word ? el('span', { text: 'Explain' }) : null],
  });
  return node;
}
