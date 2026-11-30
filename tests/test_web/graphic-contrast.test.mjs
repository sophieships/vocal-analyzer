// Essential graphics (traces, markers and boundary edges) reach 3:1 against
// the background they are drawn on, after alpha compositing (#934). Each
// expected ratio was worked out by hand from the hex values, independently
// of this file's helpers.
import assert from 'node:assert/strict';
import test from 'node:test';

import { composite, contrast, parseColor, readTokensCss, themeTokens } from './token-contrast.mjs';

// A layer is a token name; a stack lists layers bottom first, so
// ['--surface-0', '--gauge-bed'] is the gauge bed laid on the page.
const GRAPHICS = [
  {
    name: 'Practice contour target path',
    fg: ['--text-1'],
    opacity: 0.18,
    bg: ['--surface-0'],
    dark: 1.66,
    light: 1.45,
    todo: 'The composited target path is below 3:1 (#1731)',
  },
  {
    name: 'Practice pitch contour trace and its dot',
    fg: ['--metric-pitch-ink'],
    bg: ['--surface-0'],
    dark: 9.92,
    light: 5.25,
  },
  {
    name: 'Practice resonance contour trace and its dot',
    fg: ['--metric-resonance-ink'],
    bg: ['--surface-0'],
    dark: 10.6,
    light: 5.91,
  },
  {
    name: 'Band-scale pitch dot against its ring',
    fg: ['--metric-pitch-ink'],
    bg: ['--surface-1'],
    dark: 9.07,
    light: 5.9,
  },
  {
    name: 'Band-scale resonance dot against its ring',
    fg: ['--metric-resonance-ink'],
    bg: ['--surface-1'],
    dark: 9.69,
    light: 6.64,
  },
  {
    name: 'Band-scale connector on its rail, near',
    fg: ['--status-near-ink'],
    bg: ['--surface-2'],
    dark: 7.0,
    light: 4.75,
  },
  {
    name: 'Band-scale connector on its rail, out',
    fg: ['--status-out-ink'],
    bg: ['--surface-2'],
    dark: 6.69,
    light: 5.18,
  },
  // Redesign live gauge: the pitch trace inside the zone and on the bed, and the zone's inset edge.
  {
    name: 'Live pitch trace on the inside zone',
    fg: ['--metric-pitch-line'],
    opacity: '--bs-live-trace-alpha',
    bg: ['--status-in-fill'],
    dark: 4.0,
    light: 3.11,
  },
  {
    name: 'Live pitch trace on the gauge bed',
    fg: ['--metric-pitch-line'],
    opacity: '--bs-live-trace-alpha',
    bg: ['--surface-0', '--gauge-bed'],
    dark: 6.7,
    light: 4.3,
  },
  {
    name: 'Live zone edge on the gauge bed',
    fg: ['--gauge-zone-edge'],
    bg: ['--surface-0', '--gauge-bed'],
    dark: 10.36,
    light: 6.47,
  },
  {
    name: 'Live zone edge on the inside zone',
    fg: ['--gauge-zone-edge'],
    bg: ['--status-in-fill'],
    dark: 5.5,
    light: 4.67,
  },
  // Live gauge (Practice): the marker dot, the band edge to reach and the personal reference.
  {
    name: 'Live pitch marker on the gauge bed',
    fg: ['--metric-pitch-ink'],
    bg: ['--surface-0', '--gauge-bed'],
    dark: 9.92,
    light: 5.9,
  },
  {
    name: 'Live pitch marker on the inside zone',
    fg: ['--metric-pitch-ink'],
    bg: ['--status-in-fill'],
    dark: 5.27,
    light: 4.26,
  },
  {
    name: 'Live pitch marker on the zone outside it',
    fg: ['--metric-pitch-ink'],
    bg: ['--surface-2'],
    dark: 7.94,
    light: 4.77,
  },
  {
    name: 'Live resonance marker on the gauge bed',
    fg: ['--metric-resonance-ink'],
    bg: ['--surface-0', '--gauge-bed'],
    dark: 10.6,
    light: 6.64,
  },
  {
    name: 'Live resonance trace on the gauge bed',
    fg: ['--metric-resonance-line'],
    opacity: '--bs-live-trace-alpha',
    bg: ['--surface-0', '--gauge-bed'],
    dark: 7.12,
    light: 3.91,
  },
  {
    name: 'Live band edge to reach, near',
    fg: ['--status-near-ink'],
    bg: ['--surface-0', '--gauge-bed'],
    dark: 8.76,
    light: 5.87,
  },
  {
    name: 'Live band edge to reach, out',
    fg: ['--status-out-ink'],
    bg: ['--surface-0', '--gauge-bed'],
    dark: 8.37,
    light: 6.4,
  },
  {
    name: 'Personal reference line on the gauge bed',
    fg: ['--text-2'],
    bg: ['--surface-0', '--gauge-bed'],
    dark: 8.76,
    light: 7.42,
  },
];

// A token's value, following var(--name) references within the theme.
function resolve(tokens, name) {
  assert.ok(tokens[name], `token ${name} is not set`);
  const ref = tokens[name].match(/^var\((--[\w-]+)\)$/);
  return ref ? resolve(tokens, ref[1]) : tokens[name];
}

function flatten(tokens, stack) {
  return stack.reduce((under, name) => {
    const color = parseColor(resolve(tokens, name));
    return under ? composite(color, under) : color;
  }, null);
}

function painted(tokens, graphic) {
  const [r, g, b, a] = flatten(tokens, graphic.fg);
  const opacity =
    typeof graphic.opacity === 'string'
      ? Number(resolve(tokens, graphic.opacity))
      : graphic.opacity;
  return [r, g, b, a * (opacity ?? 1)];
}

test('compositing lays a translucent color over its backdrop', () => {
  assert.deepEqual(composite([255, 255, 255, 0.5], [0, 0, 0, 1]), [127.5, 127.5, 127.5, 1]);
  assert.deepEqual(composite([0, 0, 0, 0], [20, 19, 25, 1]), [20, 19, 25, 1]);
});

for (const theme of ['dark', 'light']) {
  test(`${theme} theme essential graphics on their composited backgrounds`, async (t) => {
    const tokens = themeTokens(await readTokensCss(), theme);
    for (const graphic of GRAPHICS.filter((g) => g[theme] !== undefined)) {
      const backdrop = flatten(tokens, graphic.bg);
      const ratio = contrast(composite(painted(tokens, graphic), backdrop), backdrop);
      const label = `${theme} ${graphic.name}: ${ratio.toFixed(2)}:1`;
      assert.ok(Math.abs(ratio - graphic[theme]) < 0.006, `${label}, expected ${graphic[theme]}:1`);
      if (graphic.todo) {
        await t.test(graphic.name, { todo: graphic.todo }, () => {
          assert.ok(ratio >= 3, `${label} is under 3:1`);
        });
      } else {
        assert.ok(ratio >= 3, `${label} is under 3:1`);
      }
    }
  });
}
