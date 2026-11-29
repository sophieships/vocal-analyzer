// source=web/app/components/section-header.ts
// component=Section header
import figma from 'figma';

const instance = figma.selectedInstance;
const title = JSON.stringify(instance.getString('Title'));
const caption = instance.getBoolean('Show caption')
  ? figma.code`, caption: ${JSON.stringify(instance.getString('Caption'))}`
  : '';
const action = instance.getBoolean('Show action') ? figma.code`, controls: [action]` : '';

export default {
  id: 'section-header',
  example: figma.code`sectionHeader({ title: ${title}${caption}${action} })`,
};
