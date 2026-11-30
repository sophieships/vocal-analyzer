import { el } from '../shared/dom-helpers';

/**
 * inside: moved into the band (sage). toward: closer to the band while still outside it (no
 * sage, #909). away: further from it. steady: no change. plain: a raw change without a band, with
 * no status color or glyph.
 */
type DeltaKind = 'inside' | 'toward' | 'away' | 'steady' | 'plain';

// Delta: the change since the last recording as distance to the band, a glyph and words. A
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
