import { el } from '../shared/dom-helpers';

// Section header: the title (20/600), an optional caption, then any controls (a segmented
// control, an action) at the end, wrapping under the title when the row runs out of room.
export function sectionHeader(props: { title: string; id?: string; caption?: string; controls?: HTMLElement[] }): HTMLElement {
  return el('div', { class: 'va-section-header', children: [
    el('div', { class: 'va-section-header__text', children: [
      el('h2', { class: 'va-section', text: props.title, attrs: props.id ? { id: props.id } : {} }),
      props.caption ? el('p', { class: 'va-caption', text: props.caption }) : null,
    ] }),
    props.controls?.length ? el('div', { class: 'va-section-header__controls', children: props.controls }) : null,
  ] });
}
