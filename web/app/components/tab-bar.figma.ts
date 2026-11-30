// source=web/app/components/tab-bar.ts
// component=Tab bar
import figma from 'figma';

const instance = figma.selectedInstance;
// Recordings is the current name for Studio. Progress holds the trend that used to be on Home.
const current = instance.getEnum('Current', {
  Home: 'progress',
  Studio: 'recordings',
  Practice: 'practice',
  Settings: 'settings',
});

export default {
  id: 'tab-bar',
  example: figma.code`const tabs = tabBar();
tabs.setCurrent("${current}");
tabs.root;`,
};
