// source=web/app/practice/recap-numbers.ts
// component=Standing
import figma from 'figma';

const instance = figma.selectedInstance;
const metric = instance.getEnum('Metric', {
  Pitch: 'pitch', Resonance: 'resonance', Expressiveness: 'expressiveness',
});
const label = metric[0].toUpperCase() + metric.slice(1);
const value = instance.getEnum('Status', { In: 'insideValue', Near: 'nearValue', Out: 'outsideValue' });
const delta = instance.getBoolean('Show delta') ? figma.code`
// Practice places the take's deltas below the Standing scales.
ui.recapDelta.replaceChildren(...recapDeltas(state, bands.target, where).map(delta));` : '';

export default {
  id: 'standing',
  example: figma.code`const scale = bandScale({
  metric: "${metric}", size: "standing", label: "${label}", value: ${value}, band, unit, fallback,
  reading: bandReading("${metric}", ${value}, band, unit, { marginSt }),
});${delta}`,
};
