import { el } from '../shared/dom-helpers';

interface SegmentedProps<Value extends string> {
  /** The group's accessible name, e.g. "Feedback". */
  label: string;
  /** Two to four short, exclusive options. */
  options: Array<{ value: Value; label: string }>;
  value: Value;
  onChange(value: Value): void;
}

// Segmented control: the chosen segment is raised, never colored, and carries aria-pressed.
// aria-pressed is the chosen value, so a caller that shows a value chosen elsewhere sets it there.
// Event: onChange(value) when the person picks a different segment.
export function segmented<Value extends string>(props: SegmentedProps<Value>): HTMLElement {
  if (props.options.length < 2 || props.options.length > 4) {
    throw new RangeError('A segmented control has 2 to 4 options, not ' + props.options.length);
  }
  const buttons = props.options.map((option) =>
    el('button', {
      class: 'va-seg__btn',
      text: option.label,
      attrs: { type: 'button', 'aria-pressed': String(option.value === props.value) },
      on: { click: () => choose(option.value) },
    })
  );
  function choose(value: Value) {
    if (
      buttons[props.options.findIndex((option) => option.value === value)].getAttribute(
        'aria-pressed'
      ) === 'true'
    )
      return;
    props.options.forEach((option, i) =>
      buttons[i].setAttribute('aria-pressed', String(option.value === value))
    );
    props.onChange(value);
  }
  return el('div', {
    class: 'va-seg',
    attrs: { role: 'group', 'aria-label': props.label },
    children: buttons,
  });
}
