import { svgEl } from '../shared/dom-helpers';

const BAR_W = 3;
const GAP = 3;
const HEIGHT = 40;

// Waveform: a take's loudness as mirrored bars, one per stretch of the take, drawn from the input
// levels (0–1) the take recorded. Decorative: the Play button and the times beside it carry the
// meaning. `setProgress` marks the bars already played.
export function waveform(levels: readonly number[], bars = 48) {
  const count = Math.max(1, Math.min(bars, levels.length || bars));
  const svg = svgEl('svg', {
    class: 'va-waveform',
    viewBox: `0 0 ${count * (BAR_W + GAP) - GAP} ${HEIGHT}`,
    preserveAspectRatio: 'none',
    'aria-hidden': 'true',
  });
  const rects: SVGRectElement[] = [];
  for (let i = 0; i < count; i++) {
    const from = Math.floor((i * levels.length) / count),
      to = Math.max(from + 1, Math.floor(((i + 1) * levels.length) / count));
    const peak = Math.max(0, ...levels.slice(from, to));
    const h = Math.max(2, Math.round(peak * HEIGHT));
    const rect = svgEl('rect', {
      class: 'va-waveform__bar',
      x: i * (BAR_W + GAP),
      y: (HEIGHT - h) / 2,
      width: BAR_W,
      height: h,
      rx: 1.5,
    });
    rects.push(rect);
    svg.appendChild(rect);
  }
  return {
    root: svg,
    setProgress(fraction: number) {
      const played = Math.round(Math.max(0, Math.min(1, fraction)) * count);
      rects.forEach((rect, i) => rect.toggleAttribute('data-played', i < played));
    },
  };
}
