import type { AnalysisReport } from '../application/contracts';
import { el, svgEl } from '../shared/dom-helpers';
import type { VowelSegment, VowelClassSummary } from '../application/generated';
/*
 * The two vowel charts of All measurements (STUDIO.md): the vowel space (F1 by F2, each segment a
 * dot and each vowel's median labeled with its glyph) and the per-vowel F2 bars, both in the
 * resonance hue with values and units on their axes.
 *
 * Pure layout models expose scales, ordering, point capping and label placement without a DOM;
 * the SVG renderer only runs in the browser. Colors resolve from the design tokens via var(), so
 * both themes work without JS theme plumbing.
 */

// Bars read back-to-front (u · o · a · e · i), mid-central (ə) last when detected.
const VOWEL_ORDER = ['close-back', 'mid-back', 'open', 'mid-front', 'close-front', 'mid-central'];
const VOWEL_GLYPH: Record<string, string> = {
  'close-back': 'u',
  'mid-back': 'o',
  open: 'a',
  'mid-front': 'e',
  'close-front': 'i',
  'mid-central': 'ə',
};

// Display windows (Hz); values clamp to the window edges. Front vowels (high F2) sit on the right
// and open vowels (high F1) at the bottom; bars scale from 0 Hz.
const F2_WINDOW = { low: 800, high: 2800 };
const F1_WINDOW = { low: 200, high: 900 };
const BARS_F2_MAX = 2400;
const F2_TICKS = [1000, 1500, 2000, 2500];
const F1_TICKS = [200, 400, 600, 800];
const BAR_TICKS = [0, 800, 1600, 2400];
export const POINT_CAP = 30; // most-stable segments win — articulation, not noise

function clamp01(v: number) {
  return Math.max(0, Math.min(1, v));
}
function fx(f2: number) {
  return clamp01((f2 - F2_WINDOW.low) / (F2_WINDOW.high - F2_WINDOW.low));
}
function fy(f1: number) {
  return clamp01((f1 - F1_WINDOW.low) / (F1_WINDOW.high - F1_WINDOW.low));
}

function orderIndex(vowelClass: string) {
  const i = VOWEL_ORDER.indexOf(vowelClass);
  return i === -1 ? VOWEL_ORDER.length : i;
}

// Vowel space (F1 × F2) -> per-class clusters in 0–1 plot fractions
// (x: back→front, y: close→open), capped to the most stable segments.
export function vowelSpaceModel(
  segments?: VowelSegment[] | null,
  summaries?: VowelClassSummary[] | null
) {
  const byClass: Record<string, VowelSegment[]> = {};
  (segments || []).forEach(function (seg) {
    if (!seg || seg.f1 == null || seg.f2 == null || !VOWEL_GLYPH[seg.vowel_class]) return;
    (byClass[seg.vowel_class] = byClass[seg.vowel_class] || []).push(seg);
  });
  const medians: Record<string, VowelClassSummary> = {};
  (summaries || []).forEach(function (s) {
    if (s && s.f1_median != null && s.f2_median != null) medians[s.vowel_class] = s;
  });
  const classes = Object.keys(byClass).sort(function (a, b) {
    return orderIndex(a) - orderIndex(b);
  });
  return classes.map(function (cls) {
    const segs = byClass[cls]
      .slice()
      .sort(function (a, b) {
        return (b.stability_score || 0) - (a.stability_score || 0);
      })
      .slice(0, POINT_CAP);
    const summary = medians[cls];
    // Median anchor: the summary's class median when present, else the
    // mean of the plotted points (legacy payloads without summaries).
    let mx;
    let my;
    if (summary) {
      mx = fx(summary.f2_median);
      my = fy(summary.f1_median);
    } else {
      let sx = 0;
      let sy = 0;
      segs.forEach(function (s) {
        sx += fx(s.f2);
        sy += fy(s.f1);
      });
      mx = sx / segs.length;
      my = sy / segs.length;
    }
    return {
      vowelClass: cls,
      glyph: VOWEL_GLYPH[cls],
      median: { x: mx, y: my },
      points: segs.map(function (s) {
        return { x: fx(s.f2), y: fy(s.f1) };
      }),
    };
  });
}

// Per-vowel F2 bars -> ordered u·o·a·e·i(·ə) with 0–1 height fractions.
export function vowelBarsModel(summaries?: VowelClassSummary[] | null) {
  const rows = (summaries || [])
    .filter(function (s) {
      return s && s.f2_median != null && VOWEL_GLYPH[s.vowel_class];
    })
    .slice()
    .sort(function (a, b) {
      return orderIndex(a.vowel_class) - orderIndex(b.vowel_class);
    });
  return rows.map(function (s) {
    return {
      vowelClass: s.vowel_class,
      glyph: VOWEL_GLYPH[s.vowel_class],
      f2: Math.round(s.f2_median),
      frac: clamp01(s.f2_median / BARS_F2_MAX),
      count: s.count != null ? s.count : null,
    };
  });
}

// Places a label above each anchor (px), moving it a line above any earlier label it would
// touch, or under its anchor when that would leave the plot.
export function placeLabels(anchors: Array<{ x: number; y: number }>, top: number, line = 16) {
  const placed: Array<{ x: number; y: number }> = [];
  return anchors.map(function (a) {
    const clash = function (y: number) {
      return placed.find(function (p) {
        return Math.abs(p.x - a.x) < line && Math.abs(p.y - y) < line;
      });
    };
    let y = a.y - 10;
    let hit;
    while ((hit = clash(y)) && hit.y - line >= top) y = hit.y - line;
    if (clash(y)) for (y = a.y + 22; (hit = clash(y)); y = hit.y + line);
    const at = { x: a.x, y: y };
    placed.push(at);
    return at;
  });
}

// ── browser-only SVG renderer ──────────────────────────────────────────────

// One frame for both charts: 360 units across, drawn near 1:1 on a phone so its 13-unit text
// stays at the 13 px floor (DESIGN-FOUNDATIONS.md §3).
const W = 360;
const H = 280;
const PX0 = 64;
const PX1 = 348;
const PY0 = 12;
const PY1 = 228;

function chartSvg(label: string) {
  return svgEl('svg', {
    viewBox: '0 0 ' + W + ' ' + H,
    class: 'va-chart',
    role: 'img',
    'aria-label': label,
  });
}

// The axes: a tick and its value at each of `xs` and `ys` (px, text), and each axis's name.
function axes(
  svg: SVGSVGElement,
  xs: Array<[number, string]>,
  ys: Array<[number, string]>,
  xName: string | null,
  yName: string
) {
  ys.forEach(function ([y, text]) {
    svg.appendChild(
      svgEl('line', {
        class: 'va-chart__grid',
        x1: PX0,
        x2: PX1,
        y1: y.toFixed(1),
        y2: y.toFixed(1),
      })
    );
    svg.appendChild(
      svgEl(
        'text',
        { class: 'va-chart__tick', x: PX0 - 6, y: (y + 4).toFixed(1), 'text-anchor': 'end' },
        text
      )
    );
  });
  xs.forEach(function ([x, text]) {
    svg.appendChild(
      svgEl(
        'text',
        { class: 'va-chart__tick', x: x.toFixed(1), y: PY1 + 20, 'text-anchor': 'middle' },
        text
      )
    );
  });
  svg.appendChild(svgEl('line', { class: 'va-chart__axis', x1: PX0, x2: PX1, y1: PY1, y2: PY1 }));
  if (xName)
    svg.appendChild(
      svgEl(
        'text',
        { class: 'va-chart__name', x: (PX0 + PX1) / 2, y: H - 6, 'text-anchor': 'middle' },
        xName
      )
    );
  svg.appendChild(
    svgEl(
      'text',
      {
        class: 'va-chart__name',
        x: 14,
        y: (PY0 + PY1) / 2,
        'text-anchor': 'middle',
        transform: 'rotate(-90 14 ' + (PY0 + PY1) / 2 + ')',
      },
      yName
    )
  );
}

function renderVowelSpace(model: ReturnType<typeof vowelSpaceModel>) {
  const svg = chartSvg('Vowel space, F1 by F2');
  const px = function (x: number) {
    return PX0 + x * (PX1 - PX0);
  };
  const py = function (y: number) {
    return PY0 + y * (PY1 - PY0);
  };
  axes(
    svg,
    F2_TICKS.map(function (hz) {
      return [px(fx(hz)), String(hz)] as [number, string];
    }),
    F1_TICKS.map(function (hz) {
      return [py(fy(hz)), String(hz)] as [number, string];
    }),
    'F2 (Hz)',
    'F1 (Hz)'
  );
  model.forEach(function (cluster) {
    cluster.points.forEach(function (p) {
      svg.appendChild(
        svgEl('circle', {
          class: 'va-chart__dot',
          cx: px(p.x).toFixed(1),
          cy: py(p.y).toFixed(1),
          r: 4,
        })
      );
    });
  });
  const anchors = model.map(function (c) {
    return { x: px(c.median.x), y: py(c.median.y) };
  });
  const labels = placeLabels(anchors, PY0 + 12);
  model.forEach(function (cluster, i) {
    svg.appendChild(
      svgEl('circle', {
        class: 'va-chart__median',
        cx: anchors[i].x.toFixed(1),
        cy: anchors[i].y.toFixed(1),
        r: 5,
      })
    );
    const label = svgEl(
      'text',
      {
        class: 'va-chart__label',
        x: labels[i].x.toFixed(1),
        y: labels[i].y.toFixed(1),
        'text-anchor': 'middle',
      },
      cluster.glyph
    );
    label.appendChild(svgEl('title', {}, cluster.vowelClass));
    svg.appendChild(label);
  });
  return svg;
}

function renderVowelBars(model: ReturnType<typeof vowelBarsModel>) {
  const svg = chartSvg('F2 per vowel');
  const py = function (hz: number) {
    return PY1 - (hz / BARS_F2_MAX) * (PY1 - PY0 - 16);
  };
  const gap = 12;
  const bw = (PX1 - PX0 - gap * (model.length + 1)) / model.length;
  axes(
    svg,
    model.map(function (bar, i) {
      return [PX0 + gap + i * (bw + gap) + bw / 2, bar.glyph] as [number, string];
    }),
    BAR_TICKS.map(function (hz) {
      return [py(hz), String(hz)] as [number, string];
    }),
    null,
    'F2 (Hz)'
  );
  model.forEach(function (bar, i) {
    const x = PX0 + gap + i * (bw + gap);
    const y = py(bar.frac * BARS_F2_MAX);
    svg.appendChild(
      svgEl('rect', {
        class: 'va-chart__bar',
        x: x.toFixed(1),
        y: y.toFixed(1),
        width: bw.toFixed(1),
        height: (PY1 - y).toFixed(1),
        rx: 3,
      })
    );
    svg.appendChild(
      svgEl(
        'text',
        {
          class: 'va-chart__value',
          x: (x + bw / 2).toFixed(1),
          y: (y - 6).toFixed(1),
          'text-anchor': 'middle',
        },
        bar.f2
      )
    );
  });
  return svg;
}

function figure(title: string, svg: SVGSVGElement) {
  return el('figure', {
    class: 'va-measures__chart',
    children: [el('figcaption', { class: 'va-measures__chart-title', text: title }), svg],
  });
}

/** The vowel charts this report has data for, as figures; none when it has no per-vowel formants. */
export function charts(result: AnalysisReport | null): HTMLElement[] {
  const perVowel = result?.analysis?.formants?.per_vowel;
  const spaceModel = vowelSpaceModel(perVowel?.vowel_segments, perVowel?.vowel_summaries);
  const barsModel = vowelBarsModel(perVowel?.vowel_summaries);
  return [
    spaceModel.length ? figure('Vowel space', renderVowelSpace(spaceModel)) : null,
    barsModel.length ? figure('F2 per vowel', renderVowelBars(barsModel)) : null,
  ].filter(function (node): node is HTMLElement {
    return node !== null;
  });
}
