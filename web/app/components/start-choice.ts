import { el } from '../shared/dom-helpers';
import { icon, type IconName } from './icons';
import { uniqueId } from './ids';

interface StartChoiceProps {
  icon: IconName;
  /** The choice's accessible name, styled as a link. */
  title: string;
  /** What the choice does, read as the description. */
  caption: string;
  onPress(): void;
}

// Start choice: a card that is one button, an icon in a 44 px circle beside a title and a caption.
// Event: onPress on click.
export function startChoice(props: StartChoiceProps): HTMLButtonElement {
  const id = uniqueId('va-start-choice');
  return el('button', {
    class: 'va-start-choice',
    attrs: { type: 'button', 'aria-labelledby': id, 'aria-describedby': id + '-caption' },
    on: { click: () => props.onPress() },
    children: [
      el('span', {
        class: 'va-start-choice__icon',
        attrs: { 'aria-hidden': 'true' },
        children: [icon(props.icon, 22)],
      }),
      el('span', {
        class: 'va-start-choice__text',
        children: [
          el('span', { class: 'va-start-choice__title', text: props.title, attrs: { id } }),
          el('span', {
            class: 'va-start-choice__caption',
            text: props.caption,
            attrs: { id: id + '-caption' },
          }),
        ],
      }),
    ],
  });
}
