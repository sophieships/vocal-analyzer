// jsdom cannot resolve var(), so this checks the computed tokens against the assembled release.
import { launchFirefoxWithColorScheme } from './browsers.mjs';
import { expect, skipFirstRun, test } from './fixtures.mjs';

// The config reduces motion for every spec; these tests read the full durations, and the
// reduced-motion test asks for reduce itself.
test.use({ baseURL: process.env.E2E_ORIGIN, contextOptions: { reducedMotion: 'no-preference' } });

// [token, dark RGBA, light RGBA], from the redesign's hex and alpha values.
const COLORS = [
  ['--surface-0', [20, 19, 25, 1], [242, 241, 246, 1]],
  ['--surface-1', [29, 28, 36, 1], [255, 255, 255, 1]],
  ['--surface-2', [40, 39, 47, 1], [232, 230, 238, 1]],
  ['--va-line', [54, 53, 63, 1], [214, 211, 222, 1]],
  ['--text-1', [241, 239, 244, 1], [27, 26, 33, 1]],
  ['--text-2', [180, 177, 188, 1], [86, 84, 95, 1]],
  ['--text-3', [148, 143, 156, 1], [102, 99, 111, 1]],
  ['--accent-ink', [241, 239, 244, 1], [27, 26, 33, 1]],
  ['--accent-fill', [241, 239, 244, 1], [27, 26, 33, 1]],
  ['--accent-on', [20, 19, 25, 1], [255, 255, 255, 1]],
  ['--error-ink', [255, 142, 134, 1], [190, 47, 58, 1]],
  ['--error-fill', [90, 42, 43, 1], [251, 227, 228, 1]],
  ['--status-in-ink', [143, 208, 171, 1], [38, 106, 75, 1]],
  ['--status-in-fill', [42, 74, 59, 1], [196, 226, 210, 1]],
  ['--status-near-ink', [180, 177, 188, 1], [102, 99, 111, 1]],
  ['--status-near-fill', [58, 57, 68, 1], [228, 226, 233, 1]],
  ['--status-out-ink', [167, 171, 221, 1], [79, 88, 166, 1]],
  ['--status-out-fill', [56, 60, 92, 1], [222, 224, 244, 1]],
  ['--metric-pitch-ink', [114, 201, 236, 1], [10, 108, 144, 1]],
  ['--metric-pitch-line', [114, 201, 236, 1], [26, 131, 171, 1]],
  ['--metric-pitch-fill', [114, 201, 236, 0.16], [26, 131, 171, 0.14]],
  ['--metric-resonance-ink', [229, 192, 98, 1], [120, 87, 0, 1]],
  ['--metric-resonance-line', [229, 192, 98, 1], [164, 122, 5, 1]],
  ['--metric-resonance-fill', [229, 192, 98, 0.16], [164, 122, 5, 0.14]],
  ['--metric-expressiveness-ink', [222, 147, 199, 1], [151, 60, 124, 1]],
  ['--metric-expressiveness-line', [222, 147, 199, 1], [187, 79, 155, 1]],
  ['--metric-expressiveness-fill', [222, 147, 199, 0.16], [187, 79, 155, 0.14]],
  ['--band-lane', [255, 255, 255, 0.09], [27, 26, 33, 0.07]],
  ['--scrim', [8, 8, 12, 0.55], [27, 26, 33, 0.35]],
  ['--gauge-bed', [0, 0, 0, 0], [255, 255, 255, 1]],
  ['--gauge-zone-edge', [143, 208, 171, 1], [38, 106, 75, 1]],
  ['--gauge-marker-ring', [20, 19, 25, 1], [255, 255, 255, 1]],
];

// [token, dark numbers, light numbers]: each box-shadow's color channels, then its lengths in px.
const SHADOWS = [
  ['--shadow-raise', [0, 0, 0, 0.3, 0, 1, 2, 0], [0, 0, 0, 0.12, 0, 1, 2, 0]],
  ['--shadow-sheet', [0, 0, 0, 0.4, 0, 12, 40, 0], [0, 0, 0, 0.18, 0, 12, 40, 0]],
  ['--shadow-fab', [0, 0, 0, 0.45, 0, 6, 18, 0], [0, 0, 0, 0.28, 0, 6, 18, 0]],
  [
    '--shadow-focus',
    [20, 19, 25, 0, 0, 0, 2, 241, 239, 244, 0, 0, 0, 4],
    [242, 241, 246, 0, 0, 0, 2, 27, 26, 33, 0, 0, 0, 4],
  ],
];

// Lengths, read through `width`.
const LENGTHS = {
  '--space-0-5': '2px',
  '--space-0-75': '3px',
  '--space-1': '4px',
  '--space-1-5': '6px',
  '--space-2': '8px',
  '--space-2-5': '10px',
  '--space-3': '12px',
  '--space-3-5': '14px',
  '--space-4': '16px',
  '--space-4-5': '18px',
  '--space-5': '20px',
  '--space-5-5': '22px',
  '--space-6': '24px',
  '--space-7': '28px',
  '--space-8': '32px',
  '--space-9': '36px',
  '--space-10': '40px',
  '--space-12': '48px',
  '--space-14': '56px',
  '--space-safe-bottom': '34px',
  '--va-radius-xs': '3px',
  '--radius-lane': '6px',
  '--va-radius-sm': '8px',
  '--radius-segment': '9px',
  '--radius-control': '12px',
  '--radius-zone': '12px',
  '--radius-card': '16px',
  '--radius-pill': '999px',
  '--control-h': '44px',
  '--control-h-dense': '40px',
  '--target-min': '44px',
  '--header-h-phone': '56px',
  '--tabbar-h': '84px',
  '--sidebar-w': '240px',
  '--sidebar-w-collapsed': '64px',
  '--content-max': '1120px',
  '--gutter': '16px',
  '--gutter-wide': '80px',
  '--grid-gap': '24px',
  '--bs-inline-h': '24px',
  '--bs-inline-rail': '4px',
  '--bs-inline-band': '10px',
  '--bs-inline-dot': '12px',
  '--bs-inline-ring': '2px',
  '--bs-standing-h': '48px',
  '--bs-standing-rail': '6px',
  '--bs-standing-band': '16px',
  '--bs-standing-dot': '18px',
  '--bs-standing-ring': '3px',
  '--bs-hero-h': '72px',
  '--bs-hero-rail': '8px',
  '--bs-hero-band': '26px',
  '--bs-hero-dot': '30px',
  '--bs-hero-ring': '3px',
  '--bs-connector': '2px',
  '--bs-live-dot': '28px',
  '--chart-line': '2.5px',
  '--chart-playhead': '2px',
  '--underline-offset': '3px',
  '--underline-thickness': '1.5px',
};

// [token, font-size, font-weight, line-height] at a 1280 px viewport.
const TEXT = [
  ['--text-live', '128px', '500', 128],
  ['--text-hnum', '44px', '600', 46.2],
  ['--text-cell', '24px', '600', 28.8],
  ['--text-page', '28px', '600', 33.6],
  ['--text-section', '20px', '600', 26],
  ['--text-body', '16px', '400', 24],
  ['--text-caption', '14px', '400', 20.3],
  ['--text-label', '13px', '500', 16.9],
];

function numbers(computed) {
  return [...computed.matchAll(/-?\d*\.?\d+/g)].map((match) => Number(match[0]));
}

// A computed color as [r, g, b, alpha]; rgb() has an alpha of 1.
function rgba(computed) {
  const channels = numbers(computed);
  return channels.length === 3 ? [...channels, 1] : channels;
}

function expectNumbersClose(actual, expected, label) {
  expect(actual.length, label).toBe(expected.length);
  actual.forEach((value, index) =>
    expect(value, `${label} [${index}]`).toBeCloseTo(expected[index], 2)
  );
}

// Computes `property: var(token)` on a probe inside the page's body. The probe's parent sets
// every inherited property the tests read to a value no token has, so a missing token, which
// computes as unset and inherits, cannot match an expected value.
async function computed(page, token, property, extra = {}) {
  return page.evaluate(
    ({ token, property, extra }) => {
      const parent = document.createElement('div');
      parent.style.color = 'rgb(1, 2, 3)';
      parent.style.font = '7px serif';
      document.body.append(parent);
      const probe = document.createElement('div');
      probe.style.position = 'absolute';
      for (const [name, value] of Object.entries(extra)) probe.style.setProperty(name, value);
      probe.style.setProperty(property, `var(${token})`);
      parent.append(probe);
      const style = getComputedStyle(probe);
      const result = {
        value: style.getPropertyValue(property),
        fontSize: style.fontSize,
        fontWeight: style.fontWeight,
        lineHeight: style.lineHeight,
        fontFamily: style.fontFamily,
      };
      parent.remove();
      return result;
    },
    { token, property, extra }
  );
}

// Sets the viewport, then loads the page at that width. Playwright's WebKit leaves the root's
// custom properties at the previous width's media queries after a resize of a loaded page
// (matchMedia already reports the new width), so each width gets a fresh load.
async function openAt(page, width, theme = 'dark') {
  await page.setViewportSize({ width, height: 800 });
  await openWithTheme(page, theme);
}

async function openWithTheme(page, theme) {
  // The page's stylesheets are all it needs, so it runs in every engine, WebKit included.
  await page.goto('/', { waitUntil: 'load' });
  await page.evaluate((value) => {
    document.documentElement.dataset.theme = value;
  }, theme);
}

for (const [theme, side] of [
  ['dark', 1],
  ['light', 2],
]) {
  test(`the ${theme} theme computes every redesign color, shadow and opacity token`, async ({
    page,
  }) => {
    await openWithTheme(page, theme);
    for (const row of COLORS) {
      expectNumbersClose(
        rgba((await computed(page, row[0], 'color')).value),
        row[side],
        `${theme} ${row[0]}`
      );
    }
    for (const row of SHADOWS) {
      expectNumbersClose(
        numbers((await computed(page, row[0], 'box-shadow')).value),
        row[side],
        `${theme} ${row[0]}`
      );
    }
    expect(Number((await computed(page, '--bs-live-trace-alpha', 'opacity')).value)).toBeCloseTo(
      theme === 'dark' ? 0.8 : 1,
      2
    );
  });
}

// The browser's own bar (theme-color) takes the page's background in the theme shown, whether the
// device's setting or a saved choice decides it.
for (const [device, saved, background] of [
  ['light', null, 'rgb(242, 241, 246)'],
  ['dark', null, 'rgb(20, 19, 25)'],
  ['dark', 'light', 'rgb(242, 241, 246)'],
]) {
  test(`on a ${device} device${saved ? ` with ${saved} saved` : ''} the browser bar matches the page background`, async ({
    page: emulated,
    browserName,
    playwright,
  }) => {
    // Firefox gets a browser of its own that has the device's setting (launchFirefoxWithColorScheme).
    const browser =
      browserName === 'firefox'
        ? await launchFirefoxWithColorScheme(playwright.firefox, device)
        : null;
    try {
      let page = emulated;
      if (browser) {
        const context = await browser.newContext({ baseURL: process.env.E2E_ORIGIN });
        await context.addInitScript(skipFirstRun);
        page = await context.newPage();
      }
      await page.emulateMedia({ colorScheme: device });
      if (saved)
        await page.addInitScript((value) => localStorage.setItem('va-theme', value), saved);
      await page.goto('/', { waitUntil: 'load' });
      const [bar, body] = await page.evaluate(() => {
        const probe = document.createElement('div');
        probe.style.color = document.querySelector('meta[name="theme-color"]').content;
        document.body.append(probe);
        const color = getComputedStyle(probe).color;
        probe.remove();
        return [color, getComputedStyle(document.body).backgroundColor];
      });
      expect([bar, body]).toEqual([background, background]);
    } finally {
      await browser?.close();
    }
  });
}

test('layout, chart and motion tokens compute to their values', async ({ page }) => {
  await openAt(page, 1280);
  for (const [token, expected] of Object.entries(LENGTHS)) {
    expect((await computed(page, token, 'width')).value, token).toBe(expected);
  }
  expect(Number((await computed(page, '--chart-older-take-alpha', 'opacity')).value)).toBeCloseTo(
    0.45,
    2
  );
  expect(Number((await computed(page, '--bs-live-guide-alpha', 'opacity')).value)).toBeCloseTo(
    0.35,
    2
  );
  expect(numbers((await computed(page, '--chart-dash', 'stroke-dasharray')).value)).toEqual([5, 5]);
  expect((await computed(page, '--dur-fill', 'transition-duration')).value).toBe('0.16s');
  expect((await computed(page, '--dur-sheet', 'transition-duration')).value).toBe('0.22s');
  expect((await computed(page, '--undo-window', 'transition-duration')).value).toBe('8s');
  expectNumbersClose(
    numbers((await computed(page, '--ease', 'transition-timing-function')).value),
    [0.2, 0.7, 0.2, 1],
    '--ease'
  );
  const numeric = (await computed(page, '--font-numeric', 'font-variant-numeric')).value;
  expect(numeric.split(' ').sort()).toEqual(['lining-nums', 'tabular-nums']);
  expect(
    (await computed(page, '--tracking-live', 'letter-spacing', { 'font-size': '100px' })).value
  ).toBe('-2px');
  expect(
    (await computed(page, '--tracking-display', 'letter-spacing', { 'font-size': '100px' })).value
  ).toBe('-1px');
});

test('text tokens set the size, weight, line height and Atkinson family, with breakpoints', async ({
  page,
}) => {
  await openAt(page, 1280);
  for (const [token, size, weight, lineHeight] of TEXT) {
    const style = await computed(page, token, 'font');
    expect([style.fontSize, style.fontWeight], token).toEqual([size, weight]);
    expect(Number.parseFloat(style.lineHeight), token).toBeCloseTo(lineHeight, 1);
    expect(style.fontFamily, token).toContain('Atkinson Hyperlegible Next');
  }
  const sizes = async () =>
    Promise.all(
      ['--text-live', '--text-hnum', '--text-page'].map(
        async (token) => (await computed(page, token, 'font')).fontSize
      )
    );
  expect(await sizes()).toEqual(['128px', '44px', '28px']);
  await openAt(page, 1024);
  expect(await sizes()).toEqual(['128px', '44px', '28px']);
  await openAt(page, 800);
  expect(await sizes()).toEqual(['96px', '44px', '28px']);
  await openAt(page, 390);
  expect(await sizes()).toEqual(['96px', '34px', '24px']);
});

test('reduced motion zeroes the fill and sheet durations and keeps the undo window', async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await openWithTheme(page, 'dark');
  expect((await computed(page, '--dur-fill', 'transition-duration')).value).toBe('0s');
  expect((await computed(page, '--dur-sheet', 'transition-duration')).value).toBe('0s');
  expect((await computed(page, '--undo-window', 'transition-duration')).value).toBe('8s');
});

// The va-* surface roots are live view roots, so the shipped font stays until a surface ships.
test('Atkinson Hyperlegible Next is served and no shipped view uses it yet', async ({ page }) => {
  await openWithTheme(page, 'dark');
  const fonts = await page.evaluate(async () => {
    const loaded = await document.fonts.load('400 16px "Atkinson Hyperlegible Next"');
    const family = (className) => {
      const element = document.createElement('div');
      element.className = className;
      document.body.append(element);
      const value = getComputedStyle(element).fontFamily;
      element.remove();
      return value;
    };
    return {
      loaded: loaded.map((face) => face.status),
      settings: family('va-settings'),
      outside: getComputedStyle(document.body).fontFamily,
    };
  });
  expect(fonts.loaded).toEqual(['loaded']);
  expect(fonts.settings).not.toContain('Atkinson');
  expect(fonts.outside).not.toContain('Atkinson');
});
