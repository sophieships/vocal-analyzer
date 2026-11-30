import { el } from '../shared/dom-helpers';
import { button } from './button';
import { icon } from './icons';

/*
 * Select bar (RECORDINGS-COMPONENTS.md): the count, Compare (enabled with exactly two selected)
 * and Delete (with one or more). On a phone it takes the tab bar's place while Select mode is
 * on; from 640 px it floats at the foot of the list. Events: onCompare and onDelete.
 */
export function selectBar(props: {
  label: string;
  onCompare(this: void): void;
  onDelete(this: void): void;
}) {
  const count = el('span', { class: 'va-select-bar__count', attrs: { role: 'status' } });
  const compare = button({
    label: 'Compare',
    kind: 'secondary',
    dense: true,
    onPress: props.onCompare,
  });
  const remove = button({
    label: 'Delete',
    kind: 'secondary',
    dense: true,
    onPress: props.onDelete,
  });
  remove.prepend(icon('trash-2', 18));
  const root = el('div', {
    class: 'va-select-bar',
    attrs: { role: 'toolbar', 'aria-label': props.label },
    children: [count, compare, remove],
  });
  return {
    root,
    compare,
    remove,
    setCount(selected: number) {
      count.textContent = selected + ' selected';
      compare.disabled = selected !== 2;
      remove.disabled = selected === 0;
    },
  };
}
