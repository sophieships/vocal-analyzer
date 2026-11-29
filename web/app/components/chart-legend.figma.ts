// source=web/app/components/chart-legend.ts
// component=Chart/Legend
import figma from 'figma';

export default {
  id: 'chart/legend',
  example: figma.code`chartLegend("pitch", [
  { sample: "line", label: "Recordings" },
  { sample: "dashed", label: "Practice" },
  { sample: "lane", label: "Your band" },
])`,
};
