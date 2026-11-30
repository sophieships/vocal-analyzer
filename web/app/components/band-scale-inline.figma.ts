// source=web/app/components/band-scale.ts
// component=Band-scale/Inline
import figma from 'figma';

const instance = figma.selectedInstance;
const metric = instance.getEnum('Metric', {
  Pitch: 'pitch',
  Resonance: 'resonance',
  Expressiveness: 'expressiveness',
});
const status = instance.getEnum('Status', {
  In: { value: 'insideValue', band: 'band' },
  Near: { value: 'nearValue', band: 'band' },
  Out: { value: 'outsideValue', band: 'band' },
  'No band': { value: 'value', band: 'null' },
});

export default {
  id: 'band-scale/inline',
  example: figma.code`bandScale({
  metric: "${metric}", size: "inline", label, value: ${status.value}, band: ${status.band}, unit, fallback,
  reading: bandReading("${metric}", ${status.value}, ${status.band}, unit, { marginSt }),
})`,
};
