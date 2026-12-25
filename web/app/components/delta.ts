import { el } from '../shared/dom-helpers';

/**
 * toward: closer to the target. away: further from it. steady: no change. plain: words with no
 * status color or glyph, for two readings side by side or a change without a target.
 */
type DeltaKind = 'toward' | 'away' | 'steady' | 'plain';

// Delta: a take or recording beside an earlier one, a glyph and words. A
// `span` is one clause of a line that holds several.
export function delta({
  kind,
  text,
  tag = 'p',
}: {
  kind: DeltaKind;
  text: string;
  tag?: 'p' | 'span';
}): HTMLElement {
  return el(tag, {
    class: 'va-delta va-delta--' + kind,
    children: [
      kind === 'plain'
        ? null
        : el('span', { class: 'va-delta__glyph', attrs: { 'aria-hidden': 'true' } }),
      el('span', { text }),
    ],
  });
}
