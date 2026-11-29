// source=web/app/components/segmented.ts
// component=Segmented/Segment
import figma from 'figma';

const instance = figma.selectedInstance;
const label = instance.getString('Label');
const selected = instance.getEnum('Selected', { False: 'false', True: 'true' });

export default {
  id: 'segmented/segment',
  example: figma.code`<button class="va-seg__btn" type="button" aria-pressed="${selected}">${label}</button>`,
};
