import { el } from '../shared/dom-helpers';

/** An older take's line or dot is the same sample at --chart-older-take-alpha (Compare). */
export type LegendSample = 'line' | 'dashed' | 'lane' | 'older' | 'dot' | 'older-dot';

// Chart/Legend: a sample of each series drawn beside its words, in the chart's metric hue (set
// `data-metric` on the legend). Show it only when a chart draws two series.
export function chartLegend(
  metric: string,
  items: Array<{ sample: LegendSample; label: string }>
): HTMLElement {
  return el('ul', {
    class: 'va-legend',
    attrs: { 'data-metric': metric, 'aria-label': 'Legend' },
    children: items.map((item) =>
      el('li', {
        class: 'va-legend__item',
        children: [
          el('span', {
            class: 'va-legend__sample va-legend__sample--' + item.sample,
            attrs: { 'aria-hidden': 'true' },
          }),
          el('span', { text: item.label }),
        ],
      })
    ),
  });
}
