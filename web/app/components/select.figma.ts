// source=web/app/components/select.ts
// component=Select
import figma from 'figma';

const instance = figma.selectedInstance;
const value = JSON.stringify(instance.getString('Value'));

export default {
  id: 'select',
  example: figma.code`select({ label, options, value: ${value}, onChange }).root`,
};
