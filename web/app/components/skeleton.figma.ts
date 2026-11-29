// source=web/app/components/skeleton.ts
// component=Skeleton
import figma from 'figma';

const instance = figma.selectedInstance;
const kind = instance.getEnum('Kind', { Standing: 'standing', Row: 'row', Chart: 'chart' });

export default {
  id: 'skeleton',
  example: figma.code`skeleton({ shapes: ["${kind}"], label })`,
};
