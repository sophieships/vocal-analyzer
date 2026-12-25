/*
 * Practice's controls around the gauge (PRACTICE.md decisions 7 and 13): the
 * Metric chip that chooses the live gauges and the Running header, where the exercise is a label (it cannot change mid-take) and the feedback chip is the
 * one control. A chip opens a sheet with one Segmented choice; choosing closes the sheet.
 */
import { chip } from '../components/chip';
import { segmented } from '../components/segmented';
import { openSheet } from '../components/sheet';
import { el, setText } from '../shared/dom-helpers';

type ChipKind = NonNullable<Parameters<typeof chip>[0]['kind']>;
interface Choice<Value extends string> {
  value: Value;
  label: string;
}

export function choiceChip<Value extends string>(props: {
  /** The choice's name: the sheet's title and the start of the chip's accessible name. */
  title: string;
  options: ReadonlyArray<Choice<Value>>;
  value: Value;
  kind?(value: Value): ChipKind;
  onChange(value: Value): void;
}) {
  const root = el('span', { class: 'va-choice-chip' });
  let current = props.value;
  let locked = false;
  function open(opener: HTMLElement) {
    const sheet = openSheet({
      label: props.title,
      opener,
      content: [
        el('h2', { class: 'va-sheet__title', text: props.title }),
        segmented({
          label: props.title,
          options: [...props.options],
          value: current,
          onChange: (value) => {
            sheet.close();
            props.onChange(value);
          },
        }),
      ],
    });
  }
  function draw() {
    const option = props.options.find((choice) => choice.value === current) ?? props.options[0];
    const node = chip({
      text: option.label,
      kind: props.kind?.(current),
      trailing: 'chevron-down',
      onPress: () => open(node),
    }) as HTMLButtonElement;
    node.setAttribute('aria-label', props.title + ': ' + option.label);
    node.disabled = locked;
    root.replaceChildren(node);
  }
  draw();
  return {
    root,
    set(value: Value, isLocked = false) {
      if (value === current && isLocked === locked) return;
      current = value;
      locked = isLocked;
      draw();
    },
  };
}

/** The Running header's content: the exercise as a label and the feedback chip. */
export function runningHeader(feedback: ReturnType<typeof choiceChip>) {
  const exercise = el('span', { class: 'va-practice__running-exercise' });
  return {
    root: el('div', { class: 'va-practice__running', children: [exercise, feedback.root] }),
    setExercise(title: string) {
      setText(exercise, title);
    },
  };
}

const CONTROLS = 'button, a, input, select, textarea, [contenteditable="true"], [role="button"]';
const PEEK_CONTROLS = '.va-practice__peek, .va-transport__circle';

/**
 * Space starts a take and Esc stops it (PRACTICE.md decision 7). While a take runs, Space is the
 * peek key instead: held, it peeks (Glance shows the whole gauge while it is held; Guide and Blind
 * ignore it), so it never stops or restarts the take. Space leaves a focused control its own
 * meaning, except the peek button and the transport circle, which keeps focus from Start to Stop,
 * and neither key acts inside an open sheet or dialog, where Esc closes it.
 */
export function takeKeys(host: {
  active(): boolean;
  taking(): boolean;
  start(): void;
  stop(): void;
  peek(on: boolean): void;
}) {
  document.addEventListener('keydown', (event) => {
    if (event.defaultPrevented || !host.active() || document.querySelector('dialog[open]')) return;
    const target = event.target instanceof Element ? event.target : null;
    if (event.key === 'Escape') {
      if (!event.repeat) host.stop();
      return;
    }
    if (event.key !== ' ') return;
    const control = target?.closest(CONTROLS);
    // Space still held as focus moves to a button (Esc during a peek) must not press it on release.
    if (event.repeat && target?.closest('button')) event.preventDefault();
    if (host.taking()) {
      if (control && !control.matches(PEEK_CONTROLS)) return;
      event.preventDefault();
      host.peek(true);
      return;
    }
    if (event.repeat || control) return;
    event.preventDefault();
    host.start();
  });
  document.addEventListener('keyup', (event) => {
    if (event.key !== ' ') return;
    // A button presses on Space's keyup: on the circle during a take, that press would be Stop.
    const target = event.target instanceof Element ? event.target : null;
    if (host.taking() && target?.closest(PEEK_CONTROLS)) event.preventDefault();
    host.peek(false);
  });
}
