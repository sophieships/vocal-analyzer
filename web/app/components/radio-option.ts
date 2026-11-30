import { el } from '../shared/dom-helpers';
import { uniqueId } from './ids';

interface RadioOption<Value extends string> {
  value: Value;
  label: string;
  caption?: string;
  /** A band preview; leave it out where there is no band (Tracking only). */
  preview?: Node;
}

interface RadioGroupProps<Value extends string> {
  label: string;
  options: Array<RadioOption<Value>>;
  /** The chosen option; a value outside the options leaves every option unchosen. */
  value: Value | '';
  /** Plain rows in one card instead of a card per option, so no card sits in a card. */
  rows?: boolean;
  /** Saves the choice; a choice saves on change, with no separate Save. */
  onChange(value: Value): void;
}

// Radio option: role=radio cards in a role=radiogroup, or plain 56 px rows in one card. The
// selected card has a 2 px text-1 edge and a filled radio. Arrow keys move and choose, one Tab stop for the group. On a phone
// the preview stacks under the caption. Event: onChange(value).
export function radioGroup<Value extends string>(props: RadioGroupProps<Value>): HTMLElement {
  let chosen: Value | '' = props.value;
  const cards = props.options.map((option) => {
    const labelId = uniqueId('va-radio');
    const caption = option.caption
      ? el('span', {
          class: 'va-radio__caption',
          text: option.caption,
          attrs: { id: labelId + '-caption' },
        })
      : null;
    const attrs: Record<string, string> = { role: 'radio', 'aria-labelledby': labelId };
    if (caption) attrs['aria-describedby'] = labelId + '-caption';
    return el('div', {
      class: 'va-radio',
      attrs,
      on: { click: () => choose(option.value), keydown: onKey },
      children: [
        el('span', { class: 'va-radio__mark', attrs: { 'aria-hidden': 'true' } }),
        el('span', {
          class: 'va-radio__text',
          children: [
            el('span', { class: 'va-radio__label', text: option.label, attrs: { id: labelId } }),
            caption,
          ],
        }),
        option.preview
          ? el('span', {
              class: 'va-radio__preview',
              attrs: { 'aria-hidden': 'true' },
              children: [option.preview],
            })
          : null,
      ],
    });
  });
  // With nothing chosen yet, the first option holds the group's one Tab stop.
  function paint() {
    const none = !props.options.some((option) => option.value === chosen);
    props.options.forEach((option, i) => {
      cards[i].setAttribute('aria-checked', String(option.value === chosen));
      cards[i].tabIndex = option.value === chosen || (none && i === 0) ? 0 : -1;
    });
  }
  function choose(value: Value) {
    const changed = value !== chosen;
    chosen = value;
    paint();
    cards[props.options.findIndex((option) => option.value === value)].focus();
    if (changed) props.onChange(value);
  }
  function onKey(event: KeyboardEvent) {
    const at = props.options.findIndex((option) => option.value === chosen);
    const step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[event.key];
    if (event.key === ' ' || event.key === 'Enter') {
      const index = cards.indexOf(event.currentTarget as HTMLDivElement);
      choose(props.options[index].value);
    } else if (step) {
      choose(props.options[(at + step + cards.length) % cards.length].value);
    } else {
      return;
    }
    event.preventDefault();
  }
  paint();
  return el('div', {
    class: 'va-radio-group' + (props.rows ? ' va-radio-group--rows' : ''),
    attrs: { role: 'radiogroup', 'aria-label': props.label },
    children: cards,
  });
}
