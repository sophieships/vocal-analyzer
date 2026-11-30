import { el, type Inline, inlineNodes } from '../shared/dom-helpers';
import { button } from './button';

interface EmptyStateProps {
  /** In the person's words: "Start with one short recording". */
  title: string;
  /** One or two sentences. */
  body: string;
  /** At most one, as the view's Primary; none where the action is already on screen. */
  action?: { label: string; onPress(this: void): void };
  /** A Secondary beside the action. */
  alternative?: { label: string; onPress(this: void): void };
  /** One caption line under the action. */
  note?: Inline;
}

// Empty state: sits where the content will be. Events: the action's and the alternative's onPress.
export function emptyState(props: EmptyStateProps): HTMLElement {
  const { action, alternative } = props;
  const primary = action
    ? button({ label: action.label, kind: 'primary', onPress: action.onPress })
    : null;
  return el('section', {
    class: 'va-empty',
    children: [
      el('h2', { class: 'va-empty__title', text: props.title }),
      el('p', { class: 'va-empty__body', text: props.body }),
      alternative
        ? el('div', {
            class: 'va-empty__actions',
            children: [
              primary,
              button({ label: alternative.label, kind: 'secondary', onPress: alternative.onPress }),
            ],
          })
        : primary,
      props.note ? el('p', { class: 'va-empty__note', children: inlineNodes(props.note) }) : null,
    ],
  });
}
