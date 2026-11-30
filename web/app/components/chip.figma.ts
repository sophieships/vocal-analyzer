// source=web/app/components/chip.ts
// component=Chip
import figma from 'figma';

const instance = figma.selectedInstance;
const kind = instance.getEnum('Kind', {
  Neutral: 'neutral',
  In: 'in',
  Near: 'near',
  Out: 'out',
  Error: 'error',
  Pitch: 'pitch',
  Resonance: 'resonance',
  Expressiveness: 'expressiveness',
});

export default {
  id: 'chip',
  example: figma.code`chip({ text, kind: "${kind}" })`,
};
