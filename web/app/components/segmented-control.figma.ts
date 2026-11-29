// source=web/app/components/segmented.ts
// component=Segmented control
import figma from 'figma';

export default {
  id: 'segmented-control',
  example: figma.code`segmented({
  label: "Feedback",
  options: [
    { value: "guide", label: "Guide" },
    { value: "glance", label: "Glance" },
    { value: "blind", label: "Blind" },
  ],
  value: "guide",
  onChange,
})`,
};
