// source=web/app/components/explain-control.ts
// component=Explain control
import figma from 'figma';

const instance = figma.selectedInstance;
const word = instance.getEnum('Kind', { Icon: false, Word: true });

export default {
  id: 'explain-control',
  example: figma.code`explainControl({ metric: "pitch", word: ${word}, onPress })`,
};
