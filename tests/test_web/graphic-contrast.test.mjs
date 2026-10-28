// Essential graphics (traces, markers and boundary edges) reach 3:1 against
// the background they are drawn on, after alpha compositing (#934). Each
// expected ratio was worked out by hand from the hex values, independently
// of this file's helpers.
import assert from 'node:assert/strict';
import test from 'node:test';

import { composite, contrast, parseColour, readTokensCss, themeTokens } from './token-contrast.mjs';

// A layer is a token name; a stack lists layers bottom first, so
// ['--surface-0', '--gauge-bed'] is the gauge bed laid on the page. `opacity`
// names the token the graphic is painted at, which scales its colour's alpha.
const GRAPHICS = [
  // Shipped Practice and Studio graphics, on the --ink page.
  { name: 'Practice contour target path', fg: ['--fog-2'], bg: ['--ink'], dark: 5.21, light: 4.72 },
  { name: 'Practice contour trace and its dot', fg: ['--amber-ink'], bg: ['--ink'], dark: 10.24, light: 4.53 },
  { name: 'Studio meter band on its rail', fg: ['--fog-2'], bg: ['--line'], dark: 3.83, light: 3.75 },
  { name: 'Studio meter value dot in its ink ring', fg: ['--amber-ink'], bg: ['--ink'], dark: 10.24, light: 4.53 },
  // Band-scale (Practice recap): the value dot and the connector to the band, on the --ink page.
  { name: 'Band-scale pitch dot', fg: ['--metric-pitch-ink'], bg: ['--ink'], dark: 10.23, light: 5.23 },
  { name: 'Band-scale resonance dot', fg: ['--metric-resonance-ink'], bg: ['--ink'], dark: 10.92, light: 5.89 },
  { name: 'Band-scale connector, near', fg: ['--status-near-ink'], bg: ['--ink'], dark: 9.03, light: 5.20 },
  { name: 'Band-scale connector, out', fg: ['--status-out-ink'], bg: ['--ink'], dark: 8.62, light: 5.68 },
  // Redesign live gauge: the pitch trace inside the zone and on the bed, and the zone's inset edge.
  { name: 'Live pitch trace on the inside zone', fg: ['--metric-pitch-line'], opacity: '--bs-live-trace-alpha', bg: ['--status-in-fill'], dark: 4.00, light: 3.11 },
  { name: 'Live pitch trace on the gauge bed', fg: ['--metric-pitch-line'], opacity: '--bs-live-trace-alpha', bg: ['--surface-0', '--gauge-bed'], dark: 6.70, light: 4.30 },
  { name: 'Live zone edge on the gauge bed', fg: ['--gauge-zone-edge'], bg: ['--surface-0', '--gauge-bed'], dark: 10.36, light: 6.47 },
  { name: 'Live zone edge on the inside zone', fg: ['--gauge-zone-edge'], bg: ['--status-in-fill'], dark: 5.50, light: 4.67 },
  // Live gauge (Practice): the marker dot, the band edge to reach and the personal reference.
  { name: 'Live pitch marker on the gauge bed', fg: ['--metric-pitch-ink'], bg: ['--surface-0', '--gauge-bed'], dark: 9.92, light: 5.90 },
  { name: 'Live pitch marker on the inside zone', fg: ['--metric-pitch-ink'], bg: ['--status-in-fill'], dark: 5.27, light: 4.26 },
  { name: 'Live pitch marker on the zone outside it', fg: ['--metric-pitch-ink'], bg: ['--surface-2'], dark: 7.94, light: 4.77 },
  { name: 'Live resonance marker on the gauge bed', fg: ['--metric-resonance-ink'], bg: ['--surface-0', '--gauge-bed'], dark: 10.60, light: 6.64 },
  { name: 'Live resonance trace on the gauge bed', fg: ['--metric-resonance-line'], opacity: '--bs-live-trace-alpha', bg: ['--surface-0', '--gauge-bed'], dark: 7.12, light: 3.91 },
  { name: 'Live band edge to reach, near', fg: ['--status-near-ink'], bg: ['--surface-0', '--gauge-bed'], dark: 8.76, light: 5.87 },
  { name: 'Live band edge to reach, out', fg: ['--status-out-ink'], bg: ['--surface-0', '--gauge-bed'], dark: 8.37, light: 6.40 },
  { name: 'Personal reference line on the gauge bed', fg: ['--text-2'], bg: ['--surface-0', '--gauge-bed'], dark: 8.76, light: 7.42 },
];

// A token's value, following var(--name) references within the theme.
function resolve(tokens, name) {
  assert.ok(tokens[name], `token ${name} is not set`);
  const ref = tokens[name].match(/^var\((--[\w-]+)\)$/);
  return ref ? resolve(tokens, ref[1]) : tokens[name];
}

function flatten(tokens, stack) {
  return stack.reduce((under, name) => {
    const colour = parseColour(resolve(tokens, name));
    return under ? composite(colour, under) : colour;
  }, null);
}

function painted(tokens, graphic) {
  const [r, g, b, a] = flatten(tokens, graphic.fg);
  return [r, g, b, graphic.opacity ? a * Number(resolve(tokens, graphic.opacity)) : a];
}

test('compositing lays a translucent colour over its backdrop', () => {
  assert.deepEqual(composite([255, 255, 255, 0.5], [0, 0, 0, 1]), [127.5, 127.5, 127.5, 1]);
  assert.deepEqual(composite([0, 0, 0, 0], [20, 19, 25, 1]), [20, 19, 25, 1]);
});

for (const theme of ['dark', 'light']) {
  test(`${theme} theme essential graphics reach 3:1 on their composited background`, async () => {
    const tokens = themeTokens(await readTokensCss(), theme);
    for (const graphic of GRAPHICS.filter((g) => g[theme] !== undefined)) {
      const backdrop = flatten(tokens, graphic.bg);
      const ratio = contrast(composite(painted(tokens, graphic), backdrop), backdrop);
      const label = `${theme} ${graphic.name}: ${ratio.toFixed(2)}:1`;
      assert.ok(Math.abs(ratio - graphic[theme]) < 0.006, `${label}, expected ${graphic[theme]}:1`);
      assert.ok(ratio >= 3, `${label} is under 3:1`);
    }
  });
}
