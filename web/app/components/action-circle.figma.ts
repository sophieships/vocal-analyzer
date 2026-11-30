// source=web/app/components/transport.ts
// component=Action circle
import figma from 'figma';

const instance = figma.selectedInstance;
const action = instance.getEnum('Action', {
  Practice: 'practice',
  Stop: 'stop',
  Start: 'start',
  'Try again': 'retry',
  Play: 'play',
});
const transportButton = figma.code`const controls = transport({ clock, onPress, settings });`;
const examples = {
  practice: figma.code`// The Practice action circle was retired when the Tab bar became four links.`,
  start: figma.code`${transportButton}\ncontrols.button;`,
  stop: figma.code`${transportButton}\ncontrols.setRunning(true);\ncontrols.button;`,
  retry: figma.code`${transportButton}\ncontrols.setIdleLabel("Try again");\ncontrols.button;`,
  play: figma.code`const player = takePlayer({ clock });
player.root.querySelector(".va-take-player__play");`,
};

export default {
  id: 'action-circle',
  example: examples[action],
};
