// source=web/app/components/explain-sheet.ts
// component=Explain sheet
import figma from 'figma';

const instance = figma.selectedInstance;
const layout = instance.getEnum('Layout', {
  'Phone sheet': 'The dialog opens as a bottom sheet below 640 px.',
  'Desktop popover': 'From 640 px the dialog anchors to the opener when there is room.',
});

export default {
  id: 'explain-sheet',
  example: figma.code`// ${layout}
openExplainSheet(content, opener, explains);`,
};
