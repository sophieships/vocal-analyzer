import { setControlLocked } from '../shared/control-lock';
import { el } from '../shared/dom-helpers';
import { uniqueId } from './ids';

interface RatingProps {
  question: string;
  /** A line under the question; empty or left out, the line is hidden until `setCaption` fills it. */
  caption?: string;
  /** The words under the lowest and highest choice, read as part of their names. */
  low: string;
  high: string;
  onRate(value: number): void;
}

// Rating 1–5: a radio group of native radios, so assistive technology reads one choice and the
// arrow keys move it. A click, Space or Enter rates at once. Arrow keys only move the choice; it
// counts once the person presses Enter or Space or leaves the group with Tab, so passing over a
// value on the way to another never rates the take with it. The chosen value shows raised.
export function rating(props: RatingProps) {
  const name = uniqueId('rating');
  const questionId = name + '-question',
    captionId = name + '-caption';
  const radios: HTMLInputElement[] = [];
  let browsing = false,
    pending = false;
  let locked = false;
  const commit = (value: number) => {
    pending = false;
    props.onRate(value);
  };
  const checked = () => radios.find((radio) => radio.checked) ?? null;
  const options = el('div', { class: 'va-rating__options' });
  for (let value = 1; value <= 5; value++) {
    const end = value === 1 ? props.low : value === 5 ? props.high : '';
    const radio = el('input', {
      class: 'va-rating__input',
      attrs: {
        type: 'radio',
        name,
        value: String(value),
        'aria-label': value + ' of 5' + (end ? ', ' + end : ''),
      },
    });
    radio.addEventListener('change', () => {
      if (browsing) {
        browsing = false;
        pending = true;
      } else commit(value);
    });
    radios.push(radio);
    options.append(
      el('label', {
        class: 'va-rating__option',
        children: [radio, el('span', { text: String(value), attrs: { 'aria-hidden': 'true' } })],
      })
    );
  }
  const caption = el('p', {
    class: 'va-rating__caption',
    text: props.caption ?? '',
    attrs: { id: captionId },
  });
  caption.hidden = !props.caption;
  const root = el('div', {
    class: 'va-rating',
    attrs: { role: 'radiogroup', 'aria-labelledby': questionId, 'aria-describedby': captionId },
    children: [
      el('h3', { class: 'va-rating__question', text: props.question, attrs: { id: questionId } }),
      caption,
      options,
      el('div', {
        class: 'va-rating__ends',
        attrs: { 'aria-hidden': 'true' },
        children: [el('span', { text: props.low }), el('span', { text: props.high })],
      }),
    ],
  });
  root.addEventListener('keydown', (event) => {
    const arrow = event.key.startsWith('Arrow');
    if (locked) {
      if (arrow || event.key === 'Enter' || event.key === ' ') event.preventDefault();
      return;
    }
    if (arrow) browsing = true;
    else if ((event.key === 'Enter' || (event.key === ' ' && pending)) && checked()) {
      event.preventDefault();
      commit(Number(checked()!.value));
    }
  });
  root.addEventListener('pointerdown', () => {
    browsing = false;
  });
  root.addEventListener('focusout', (event) => {
    if (!locked && pending && checked() && !root.contains(event.relatedTarget as Node | null))
      commit(Number(checked()!.value));
  });
  return {
    root,
    radios,
    /** Shows `value` as chosen, or none, without rating. */
    set(value: number | null) {
      browsing = pending = false;
      radios.forEach((radio) => {
        radio.checked = Number(radio.value) === value;
      });
    },
    setLocked(value: boolean) {
      locked = value;
      radios.forEach((radio) => setControlLocked(radio, value));
    },
    setCaption(text: string) {
      caption.textContent = text;
      caption.hidden = !text;
    },
    /** Focuses the chosen value, or the first. */
    focus() {
      (checked() ?? radios[0]).focus();
    },
  };
}
