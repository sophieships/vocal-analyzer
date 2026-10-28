/*
 * Practice's controls around the gauge (PRACTICE.md decisions 7 and 13; #1084 items 1 and 3): the
 * Metric chip that chooses the live gauges, the Mic picker naming the microphone, and the Running
 * header, where the exercise is a label (it cannot change mid-take) and the feedback chip is the
 * one control. A chip opens a sheet with one Segmented choice; choosing closes the sheet.
 */
import { chip } from '../components/chip';
import { icon } from '../components/icons';
import { segmented } from '../components/segmented';
import { openSheet } from '../components/sheet';
import { el, setText } from '../shared/dom-helpers';

type ChipKind = NonNullable<Parameters<typeof chip>[0]['kind']>;
interface Choice<Value extends string> { value: Value; label: string }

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
    const sheet = openSheet({ label: props.title, opener, content: [
      el('h2', { class: 'va-sheet__title', text: props.title }),
      segmented({ label: props.title, options: [...props.options], value: current, onChange: value => {
        sheet.close();
        props.onChange(value);
      } }),
    ] });
  }
  function draw() {
    const option = props.options.find(choice => choice.value === current) ?? props.options[0];
    const node = chip({ text: option.label, kind: props.kind?.(current), trailing: 'chevron-down', onPress: () => open(node) }) as HTMLButtonElement;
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

/** The microphone the browser will use: its name once the browser shares names (after a take's permission). */
export function micPicker() {
  const name = el('span', { class: 'va-mic__name', text: 'Microphone' });
  return {
    root: el('div', { class: 'va-mic', children: [icon('mic', 20), name] }),
    refresh() {
      void navigator.mediaDevices?.enumerateDevices?.().then(devices => {
        const inputs = devices.filter(device => device.kind === 'audioinput');
        const used = inputs.find(device => device.deviceId === 'default') ?? inputs[0];
        setText(name, used?.label.replace(/^Default - /, '') || 'Microphone');
      }, () => setText(name, 'Microphone'));
    },
  };
}

/** The Running header's content: the exercise as a label and the feedback chip. */
export function runningHeader(feedback: ReturnType<typeof choiceChip>) {
  const exercise = el('span', { class: 'va-practice__running-exercise' });
  return {
    root: el('div', { class: 'va-practice__running', children: [exercise, feedback.root] }),
    setExercise(title: string) { setText(exercise, title); },
  };
}

/**
 * Space starts a take and Esc stops it (PRACTICE.md decision 8). Space leaves a focused control
 * its own meaning, and neither key acts inside an open sheet or dialog, where Esc closes it.
 */
export function takeKeys(host: { active(): boolean; start(): void; stop(): void }) {
  document.addEventListener('keydown', event => {
    if (event.defaultPrevented || event.repeat || !host.active()) return;
    const target = event.target instanceof Element ? event.target : null;
    if (target?.closest('[role="dialog"], dialog')) return;
    if (event.key === 'Escape') { host.stop(); return; }
    if (event.key !== ' ' || target?.closest('button, a, input, select, textarea, [contenteditable="true"], [role="button"]')) return;
    event.preventDefault();
    host.start();
  });
}
