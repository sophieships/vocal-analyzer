// source=web/app/components/confirm-sheet.ts
// component=Confirm sheet
import figma from 'figma';

export default {
  id: 'confirm-sheet',
  example: figma.code`await confirmSheet({
  title: "Discard this take?",
  body: "It was never saved, so its recording and numbers are deleted for good.",
  confirmLabel: "Discard the take",
}, opener)`,
};
