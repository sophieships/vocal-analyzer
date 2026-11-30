// source=web/app/components/field.ts
// component=Field
import figma from 'figma';

const instance = figma.selectedInstance;
const value = Number(instance.getString('Value'));
const unit = JSON.stringify(instance.getString('Unit'));
const invalid = instance.getEnum('State', { Default: false, Error: true });
const change = invalid
  ? figma.code`
// A rejected edit shows the message from validate and sets aria-invalid.
field.querySelector("input").dispatchEvent(new Event("change"));`
  : '';

export default {
  id: 'field',
  example: figma.code`const field = numberField({ label, value: ${value}, unit: ${unit}, validate: ${invalid ? '() => message' : 'validate'}, onSave });${change}`,
};
