import { el } from '../shared/dom-helpers';

/** "Read more": a quiet button-styled link to a user-guide page, opened in a new tab so leaving never ends a take. */
export function readMoreLink(href: string, about: string): HTMLAnchorElement {
  return el('a', {
    class: 'va-btn va-btn--quiet',
    text: 'Read more',
    attrs: {
      href,
      target: '_blank',
      rel: 'noopener',
      'aria-label': 'Read more about ' + about + ' in the user guide (opens in a new tab)',
    },
  });
}
