// source=web/app/components/band-scale.ts
// component=Band-scale/Standing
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
  'Low confidence': { value: 'value', band: 'band', low: true },
});
const low = status.low === true;
const references = instance.getBoolean('Reference ranges')
  ? figma.code`
// Reference ranges appear in the help sheet.`
  : '';

export default {
  id: 'band-scale/standing',
  example: figma.code`bandScale({
  metric: "${metric}", size: "standing", label, value: ${status.value}, band: ${status.band}, unit, fallback,
  reading: bandReading("${metric}", ${status.value}, ${status.band}, unit, { marginSt, approx: ${low} }),
  lowConfidence: ${low},
})${references}`,
};
