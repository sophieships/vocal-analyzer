// source=web/app/components/status-pill.ts
// component=Status pill
import figma from 'figma';

const instance = figma.selectedInstance;
const value = instance.getEnum('Status', {
  In: 'insideValue',
  Near: 'nearValue',
  Out: 'outsideValue',
});

export default {
  id: 'status-pill',
  example: figma.code`statusPill(bandReading("pitch", ${value}, band, "Hz", { marginSt }))`,
};
