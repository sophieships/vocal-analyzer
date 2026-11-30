import { el } from '../shared/dom-helpers';
import { icon } from './icons';
import { uniqueId } from './ids';

interface SummaryRowProps {
  /** The section's id, which the desktop index scrolls to. */
  id: string;
  title: string;
  content: Node[];
}

export interface SummaryRow {
  root: HTMLElement;
  /** The section's current values in plain words ("Resonance in Hz."). */
  setSummary(text: string): void;
  /** True on a phone, where the row opens in place; otherwise the section is always open. */
  setCollapsible(collapsible: boolean): void;
}

// Summary row (SETTINGS.md "Phone hierarchy"): on a phone, a row with the section's title, one
// sentence naming its current values and a chevron, which opens the section in place. Opened, the
// row is the section's plain heading, so no card sits in a card; pressing it again closes the
// section. Elsewhere the heading is plain text and the section stays open.
export function summaryRow(props: SummaryRowProps): SummaryRow {
  const titleId = uniqueId('va-summary');
  const bodyId = titleId + '-body';
  const title = el('span', { class: 'va-section', text: props.title, attrs: { id: titleId } });
  const line = el('span', { class: 'va-caption va-summary__line' });
  const toggle = el('button', {
    class: 'va-summary__toggle',
    attrs: { type: 'button', 'aria-expanded': 'false', 'aria-controls': bodyId },
  });
  const heading = el('h2', { class: 'va-summary__head' });
  const body = el('div', {
    class: 'va-summary__body',
    attrs: { id: bodyId },
    children: props.content,
  });
  const root = el('section', {
    class: 'va-summary',
    attrs: { id: props.id, 'aria-labelledby': titleId },
    children: [heading, body],
  });
  let collapsible = false;
  function show(open: boolean) {
    toggle.setAttribute('aria-expanded', String(open));
    body.hidden = collapsible && !open;
  }
  toggle.addEventListener('click', () => show(toggle.getAttribute('aria-expanded') !== 'true'));
  function setCollapsible(next: boolean) {
    collapsible = next;
    if (next) {
      toggle.replaceChildren(
        el('span', { class: 'va-summary__text', children: [title, line] }),
        icon('chevron-down')
      );
      heading.replaceChildren(toggle);
    } else {
      heading.replaceChildren(title);
    }
    show(false);
  }
  setCollapsible(false);
  return {
    root,
    setSummary: (text) => {
      line.textContent = text;
    },
    setCollapsible,
  };
}

// A row that leads somewhere else (Help, Benchmarks): the same row, with a chevron pointing on.
export function summaryLink(props: {
  title: string;
  summary: string;
  href: string;
  newTab?: boolean;
}): HTMLAnchorElement {
  const attrs: Record<string, string> = { href: props.href };
  if (props.newTab) Object.assign(attrs, { target: '_blank', rel: 'noopener' });
  return el('a', {
    class: 'va-summary__toggle va-summary__toggle--link',
    attrs,
    children: [
      el('span', {
        class: 'va-summary__text',
        children: [
          el('span', { class: 'va-section', text: props.title }),
          el('span', { class: 'va-caption va-summary__line', text: props.summary }),
        ],
      }),
      icon('chevron-right'),
    ],
  });
}
