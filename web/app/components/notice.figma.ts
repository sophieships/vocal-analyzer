// source=web/app/components/notice.ts
// component=Notice
import figma from 'figma';

const instance = figma.selectedInstance;
const state = instance.getEnum('Kind', {
  Progress: { kind: 'progress', title: 'Analyzing your take' },
  Warning: { kind: 'warning', title: "Couldn't check the full analysis" },
  Error: { kind: 'error', title: 'The full analysis failed' },
  Offline: { kind: 'offline', title: "You're offline" },
  Finished: { kind: 'finished', title: 'The full reading is ready' },
});
const layout = instance.getEnum('Layout', {
  Desktop: 'Actions sit in the trailing column.',
  Phone: 'Actions wrap below the notice text.',
});
const fraction = state.kind === 'progress' ? ', fraction' : '';

export default {
  id: 'notice',
  example: figma.code`// ${layout}
notice({ kind: "${state.kind}", title: ${JSON.stringify(state.title)}${fraction}, caption, actions })`,
};
