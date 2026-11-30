// source=web/app/components/header.ts
// component=Header/Phone
import figma from 'figma';

const instance = figma.selectedInstance;
const offline = instance.getBoolean('Offline');
const state = instance.getEnum('State', { Rest: 'rest', Scrolled: 'scrolled', Running: 'running' });
const slot =
  state === 'running'
    ? figma.code`
top.setSlot(runningHeader.root);`
    : '';

export default {
  id: 'header/phone',
  example: figma.code`const top = header({ onToggleTheme, onOffline });
top.setState("${state}", pageName);${slot}
top.setOffline(${offline});
top.root;`,
};
