/*
 * A neutral personal reference on a live gauge's value axis: a value the person set from their own
 * voice, drawn without a verdict color, goal band or score. Four variants: none draws nothing;
 * live is a value frozen from the gauge, with the spread its reading had; saved is a value pinned
 * from a saved take; unavailable is a saved take whose audio is gone, so it can be read but not
 * played back. Each mark names its source, its task and the estimator that read it.
 */
import { el, setAttr, setText } from '../shared/dom-helpers';
import { place, type Domain } from './band-domain';
import type { Range } from './status-pill';

export type ReferenceMark =
  | { variant: 'none' }
  | {
      variant: 'live' | 'saved' | 'unavailable';
      value: number;
      spread: Range | null;
      source: string;
      task: string;
      estimator: string;
    };

export type ReferenceNodes = { line: HTMLElement; spread: HTMLElement; label: HTMLElement };

const top = (value: number, domain: Domain) =>
  Math.round((1 - place(value, domain).fraction) * 10000) / 100 + '%';

export function referenceNodes(): ReferenceNodes {
  return {
    line: el('div', { class: 'lg-ref', attrs: { hidden: '' } }),
    spread: el('div', { class: 'lg-ref-spread', attrs: { hidden: '' } }),
    label: el('span', { class: 'lg-ref-label', attrs: { hidden: '' } }),
  };
}

/** Places `mark` on a vertical axis over `domain`; `format` writes a canonical value with its unit. */
export function drawReference(
  nodes: ReferenceNodes,
  mark: ReferenceMark,
  domain: Domain,
  format: (value: number) => string
) {
  const shown = mark.variant !== 'none';
  for (const node of Object.values(nodes)) if (node.hidden === shown) node.hidden = !shown;
  if (mark.variant === 'none') return;
  for (const node of [nodes.line, nodes.label]) {
    setAttr(node, 'data-variant', mark.variant);
    if (node.style.top !== top(mark.value, domain)) node.style.top = top(mark.value, domain);
  }
  const spread = mark.variant === 'live' ? mark.spread : null;
  if (nodes.spread.hidden !== !spread) nodes.spread.hidden = !spread;
  if (spread) {
    const [low, high] = [Math.min(spread.low, spread.high), Math.max(spread.low, spread.high)];
    nodes.spread.style.top = top(high, domain);
    nodes.spread.style.height =
      Math.round((place(high, domain).fraction - place(low, domain).fraction) * 10000) / 100 + '%';
  }
  const audio = mark.variant === 'unavailable' ? ' and its audio is unavailable' : '';
  setText(
    nodes.label,
    `The ${mark.source} (${mark.task}) reads ${format(mark.value)} with ${mark.estimator}${audio}.`
  );
}
