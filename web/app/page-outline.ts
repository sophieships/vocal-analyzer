import { el } from './shared/dom-helpers';

/** One row of an outline: `columns` boxes side by side, `height` pixels tall. */
export interface OutlineRow {
  height: number;
  columns?: number;
}

// Empty boxes where a page's sections will be, shown while its data loads, so
// the page's layout is on screen at once. The boxes hold no text or numbers,
// so the outline does not read as a finished page with missing values.
export function pageOutline(label: string, rows: OutlineRow[]): HTMLDivElement {
  return el('div', {
    attrs: { role: 'status', 'aria-label': label, 'aria-busy': 'true' },
    style: 'display:flex;flex-direction:column;gap:24px;padding-top:32px;padding-bottom:32px',
    children: rows.map(function (row) {
      const boxes: HTMLElement[] = [];
      for (let i = 0; i < (row.columns || 1); i++) {
        boxes.push(
          el('div', {
            attrs: { 'aria-hidden': 'true' },
            style:
              'flex:1;min-width:0;height:' +
              row.height +
              'px;border:1px solid var(--va-line);border-radius:12px;' +
              'background:color-mix(in srgb, var(--text-2) 8%, transparent);' +
              'animation:breathe 1.6s ease-in-out infinite',
          })
        );
      }
      return el('div', { style: 'display:flex;gap:16px', children: boxes });
    }),
  });
}
