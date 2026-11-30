import { el } from '../shared/dom-helpers';

// Section header: the title (20/600) with an optional Explain control beside it, an optional
// caption, then any controls (a segmented control, an action) at the end, wrapping under the
// title when the row runs out of room.
export function sectionHeader(props: {
  title: string;
  id?: string;
  explain?: HTMLElement;
  caption?: string;
  controls?: HTMLElement[];
}): HTMLElement {
  const title = el('h2', {
    class: 'va-section',
    text: props.title,
    attrs: props.id ? { id: props.id } : {},
  });
  return el('div', {
    class: 'va-section-header',
    children: [
      el('div', {
        class: 'va-section-header__text',
        children: [
          props.explain
            ? el('div', { class: 'va-section-header__title', children: [title, props.explain] })
            : title,
          props.caption ? el('p', { class: 'va-caption', text: props.caption }) : null,
        ],
      }),
      props.controls?.length
        ? el('div', { class: 'va-section-header__controls', children: props.controls })
        : null,
    ],
  });
}
