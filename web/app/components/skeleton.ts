import { el } from '../shared/dom-helpers';

type SkeletonShape = 'standing' | 'row' | 'chart';

// Skeleton: placeholder shapes in surface 2 where content is loading, with no motion. Screen
// readers hear the label once ("Loading your progress").
export function skeleton(props: { shapes: SkeletonShape[]; label?: string }): HTMLElement {
  return el('div', {
    class: 'va-skeleton',
    attrs: { role: 'status' },
    children: [
      el('span', { class: 'va-visually-hidden', text: props.label ?? 'Loading your progress' }),
      ...props.shapes.map((shape) =>
        el('div', { class: 'va-skeleton__' + shape, attrs: { 'aria-hidden': 'true' } })
      ),
    ],
  });
}
