/*
 * The band lane (DESIGN-COMPONENTS.md, Charts): the person's band across a chart, a `--band-lane`
 * fill with 1 px solid `--text-3` edges at its low and high value. The SVG lane serves the Progress
 * trend; the canvas edges serve the reading's timeline lanes and Compare, which keep their own fill.
 */
import { svgEl } from '../shared/dom-helpers';

/** The lane between `yHigh` (top) and `yLow` (bottom), from `x` across `width`, as SVG. */
export function bandLaneSvg(x: number, width: number, yHigh: number, yLow: number): SVGGElement {
  const lane = svgEl('g', { class: 'va-band-lane', 'aria-hidden': 'true' });
  lane.append(
    svgEl('rect', {
      class: 'va-band-lane__fill',
      x,
      y: yHigh,
      width,
      height: Math.max(0, yLow - yHigh),
      rx: 6,
    }),
    svgEl('line', { class: 'va-band-lane__edge', x1: x, y1: yHigh, x2: x + width, y2: yHigh }),
    svgEl('line', { class: 'va-band-lane__edge', x1: x, y1: yLow, x2: x + width, y2: yLow })
  );
  return lane;
}

/** The lane's two edges on a canvas, from `x0` to `x1`, in `color` (the resolved `--text-3`). */
export function strokeBandLaneEdges(
  ctx: CanvasRenderingContext2D,
  x0: number,
  x1: number,
  yHigh: number,
  yLow: number,
  color: string
) {
  ctx.strokeStyle = color;
  ctx.lineWidth = 1;
  ctx.setLineDash([]);
  ctx.beginPath();
  ctx.moveTo(x0, yHigh);
  ctx.lineTo(x1, yHigh);
  ctx.moveTo(x0, yLow);
  ctx.lineTo(x1, yLow);
  ctx.stroke();
}
