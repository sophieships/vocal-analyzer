// source=web/app/list-rows.ts
// component=List row
import figma from 'figma';

const instance = figma.selectedInstance;
const name = JSON.stringify(instance.getString('Name'));
const analyzing = instance.getEnum('State', { Default: false, Analyzing: true });
const layout = instance.getEnum('Layout', {
  Desktop: 'The row uses separate columns for its text, value and end action.',
  Phone: 'The text and value reflow in the same row.',
});
const row = analyzing
  ? figma.code`jobRow(id, { ...entry, filename: ${name}, hasJob: true, status: "analyzing" }, context)`
  : figma.code`sessionRow({ ...session, label: ${name} }, context)`;

export default {
  id: 'list-row',
  example: figma.code`// ${layout}
${row}`,
};
