// source=web/app/practice/recap-scales.ts
// component=Standing
import figma from 'figma';

const instance = figma.selectedInstance;
const metric = instance.getEnum('Metric', {
  Pitch: { field: 'medianPitch', index: 0 },
  Resonance: { field: 'medianDispersion', index: 1 },
  Expressiveness: null,
});
const value = instance.getEnum('Status', {
  In: 'insideValue',
  Near: 'nearValue',
  Out: 'outsideValue',
});
const delta = instance.getBoolean('Show delta')
  ? figma.code`
// Practice places any available deltas below the scales.
ui.recapDelta.replaceChildren(...recapDeltas(state, bands.target, where).map(delta));`
  : '';

export default {
  id: 'standing',
  example: metric
    ? figma.code`recapScales({ ...input, ${metric.field}: ${value} })[${metric.index}];${delta}`
    : figma.code`// The Practice recap covers Pitch and Median live resonance. Expressiveness has no recap Standing.`,
};
