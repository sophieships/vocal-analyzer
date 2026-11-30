import { el } from '../shared/dom-helpers';
import { uniqueId } from './ids';

interface FieldProps {
  label: string;
  /** Shown inside the field at its end, e.g. "Hz". */
  unit: string;
  value: number;
  step?: number;
  /**
   * Why the value cannot be saved, in words ("Not saved: your band is still 165–255 Hz"), or
   * null when it can. Receives NaN for an empty field or one that holds no number.
   */
  validate(value: number): string | null;
  onSave(value: number): void;
}

// Field: a number input with its unit. Event: onSave(value) on change, only for a value that
// validate accepts. Otherwise the edge turns error ink and the message shows under the field;
// the unit and the message describe the input through aria-describedby.
export function numberField(props: FieldProps): HTMLElement {
  const id = uniqueId('va-field');
  const unitId = id + '-unit';
  const messageId = id + '-message';
  const input = el('input', {
    class: 'va-field__input',
    attrs: {
      id,
      type: 'number',
      inputmode: 'decimal',
      step: props.step ?? 'any',
      'aria-describedby': unitId,
    },
  });
  input.value = String(props.value);
  const message = el('p', { class: 'va-field__message', attrs: { id: messageId, hidden: '' } });
  input.addEventListener('change', () => {
    const value = input.value.trim() === '' ? Number.NaN : Number(input.value);
    const problem = props.validate(value);
    input.setAttribute('aria-invalid', String(problem !== null));
    input.setAttribute('aria-describedby', problem === null ? unitId : unitId + ' ' + messageId);
    message.textContent = problem ?? '';
    message.hidden = problem === null;
    if (problem === null) props.onSave(value);
  });
  return el('div', {
    class: 'va-field',
    children: [
      el('label', { class: 'va-field__label', text: props.label, attrs: { for: id } }),
      el('span', {
        class: 'va-field__box',
        children: [
          input,
          el('span', { class: 'va-field__unit', text: props.unit, attrs: { id: unitId } }),
        ],
      }),
      message,
    ],
  });
}
