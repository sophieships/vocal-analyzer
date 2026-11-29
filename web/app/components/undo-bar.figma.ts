// source=web/app/components/undo-bar.ts
// component=Undo bar
import figma from 'figma';

const instance = figma.selectedInstance;
const layout = instance.getEnum('Layout', {
  Desktop: 'An app-level bar sits at the foot of the view.',
  Phone: 'An app-level bar sits above the Tab bar.',
});

export default {
  id: 'undo-bar',
  example: figma.code`// ${layout}
const bar = undoBar({ onUndo, onHold });
bar.show("Deleted reading-week-3.wav");`,
};
