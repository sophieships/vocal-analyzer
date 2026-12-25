// source=web/app/components/transport.ts
// component=Transport
import figma from 'figma';

const instance = figma.selectedInstance;
const inBand = instance.getBoolean('Show time in band') ? 'inBandS' : 'null';

export default {
  id: 'transport',
  example: figma.code`const controls = transport({ clock, onPress, settings });
controls.setRunning(true);
controls.render({ elapsedS, inBandS: ${inBand}, range: "your band", level });
controls.root;`,
};
