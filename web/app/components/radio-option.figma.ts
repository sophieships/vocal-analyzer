// source=web/app/components/radio-option.ts
// component=Radio option
import figma from 'figma';

const instance = figma.selectedInstance;
const selected = instance.getEnum('Selected', { False: false, True: true });
const value = selected ? 'option.value' : 'otherOption.value';
const layout = instance.getEnum('Layout', {
  Desktop: 'The band preview sits beside the label and caption.',
  Phone: 'The band preview stacks below the label and caption.',
});

export default {
  id: 'radio-option',
  example: figma.code`// ${layout}
radioGroup({ label, options, value: ${value}, onChange })`,
};
