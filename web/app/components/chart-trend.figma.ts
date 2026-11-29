// source=web/app/components/trend-chart.ts
// component=Chart/Trend
import figma from 'figma';

const instance = figma.selectedInstance;
const fill = instance.getEnum('Layout', { Desktop: true, Phone: false });

export default {
  id: 'chart/trend',
  example: figma.code`trendChart({ ...props, fill: () => ${fill} })`,
};
