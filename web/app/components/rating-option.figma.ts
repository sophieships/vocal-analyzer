// source=web/app/components/rating.ts
// component=Rating/Option
import figma from 'figma';

const instance = figma.selectedInstance;
const selected = instance.getEnum('Selected', { False: false, True: true });
const paint = selected ? figma.code`\ncontrol.set(3);` : '';

export default {
  id: 'rating/option',
  example: figma.code`const control = rating({ question, low, high, onRate });${paint}
control.radios[2].closest("label");`,
};
