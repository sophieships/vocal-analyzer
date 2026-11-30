// source=web/app/components/live-gauge.ts
// component=Live gauge
import figma from 'figma';

const instance = figma.selectedInstance;
const value = instance.getEnum('Status', {
  In: 'insideValue',
  Out: 'outsideValue',
  Near: 'nearValue',
});

export default {
  id: 'live-gauge',
  example: figma.code`const gauge = liveGauge({ metric: "pitch", name: "Pitch", numeral, unit });
const value = ${value};
const reading = bandReading("pitch", value, band, "Hz", { marginSt });
gauge.setScale({ band, near: reading.near, contour: null, fallback });
gauge.render({ value, marker: value, trace, reading, atMs: 0 });
gauge.render({ value, marker: value, trace, reading, atMs: 200 });
gauge.root;`,
};
