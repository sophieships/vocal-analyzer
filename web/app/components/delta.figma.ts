// source=web/app/components/delta.ts
// component=Delta
import figma from 'figma';

const instance = figma.selectedInstance;
const direction = instance.getEnum('Direction', {
  Toward: 'toward',
  Away: 'away',
  Steady: 'steady',
});

export default {
  id: 'delta',
  example: figma.code`delta({ kind: "${direction}", text })`,
};
