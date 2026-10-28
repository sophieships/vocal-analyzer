import { el, errorMessage } from '../shared/dom-helpers';
import { uniqueId } from './ids';

interface SwitchProps {
  /** Shown to the switch's left; it is the switch's accessible name. */
  label: string;
  checked: boolean;
  /** Saves the new state. A rejection puts the switch back. */
  onChange(checked: boolean): Promise<void> | void;
  /** A save status the caller keeps (Settings' "Saving…", "Saved", "Didn't save · Retry"); the switch then writes none of its own. */
  status?: HTMLElement;
}

// Switch: 48 × 28 drawn, 44 px tall to press. Event: onChange(checked); once the save resolves,
// "Saved" appears beside the switch and is announced politely.
export function switchControl(props: SwitchProps): HTMLElement {
  const id = uniqueId('va-switch');
  const status = props.status ?? el('span', { class: 'va-switch__status', attrs: { role: 'status' } });
  const say = (text: string) => { if (!props.status) status.textContent = text; };
  const control = el('button', {
    class: 'va-switch',
    attrs: { id, type: 'button', role: 'switch', 'aria-checked': String(props.checked) },
    on: { click: () => { void toggle(); } },
  });
  async function toggle() {
    const checked = control.getAttribute('aria-checked') !== 'true';
    control.setAttribute('aria-checked', String(checked));
    say('');
    try {
      await props.onChange(checked);
      say('Saved');
    } catch (error) {
      control.setAttribute('aria-checked', String(!checked));
      say('Not saved: ' + errorMessage(error));
    }
  }
  return el('div', { class: 'va-switch-row', children: [
    el('label', { class: 'va-switch-row__label', text: props.label, attrs: { for: id } }), control, status,
  ] });
}
