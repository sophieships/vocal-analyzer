import { svgEl } from '../shared/dom-helpers';

// Brand/Mark: three rounded bars on an ink rounded square (radius 9/32), a value with its band
// either side. The square is --accent-fill and the bars --accent-on in both themes; nothing
// recolors it (DESIGN.md §6).
export function brandMark(size: number): SVGSVGElement {
  const svg = svgEl('svg', {
    class: 'va-mark',
    width: size,
    height: size,
    viewBox: '0 0 32 32',
    'aria-hidden': 'true',
  });
  svg.appendChild(svgEl('rect', { width: 32, height: 32, rx: 9, fill: 'var(--accent-fill)' }));
  for (const [x, y, height] of [
    [9, 12, 8],
    [14.5, 8, 16],
    [20, 11, 10],
  ]) {
    svg.appendChild(svgEl('rect', { x, y, width: 3, height, rx: 1.5, fill: 'var(--accent-on)' }));
  }
  return svg;
}
