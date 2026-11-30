/*
 * The canvas palette the Studio timeline and Compare draw with (timeline.ts, compare.ts). A canvas
 * cannot read `var()`, so refreshPalette resolves each entry from the live design tokens.
 */
// The dark theme's values (tokens.css), until refreshPalette re-resolves every entry from the live
// tokens, so the canvas follows data-theme like the rest of the page. Solid entries are the
// tokens' hex values; the translucent ones derive from a token and an alpha.
export const TL = {
  bg: '#141319', // --surface-0
  grid: '#36353f', // --va-line
  axisText: '#948f9c', // --text-3
  laneLabel: '#b4b1bc', // --text-2
  cursor: '#f1eff4', // --text-1
  pitch: '#72c9ec', // --metric-pitch-line
  disp: '#e5c062', // --metric-resonance-line
  pitchOlder: 'rgba(114,201,236,0.45)', // --metric-pitch-line at --chart-older-take-alpha
  dispOlder: 'rgba(229,192,98,0.45)', // --metric-resonance-line at --chart-older-take-alpha
  band: 'rgba(255,255,255,0.09)', // --band-lane
  bandEdge: '#948f9c', // --text-3
  bandText: '#948f9c', // --text-3
  wave: 'rgba(148,143,156,0.5)', // --text-3 at half strength
  wordBg: '#28272f', // --surface-2
  wordText: '#b4b1bc', // --text-2
  wordCurrent: 'rgba(241,239,244,0.22)', // --accent-fill at 22 %
  wordCurrentText: '#f1eff4', // --text-1
  inside: '#8fd0ab', // --status-in-ink
  outside: '#a7abdd', // --status-out-ink
};

// Stroke widths in px: the metric lines (--chart-line) and the playhead (--chart-playhead).
export const STROKE = { line: 2.5, playhead: 2 };

// "#rgb"/"#rrggbb" -> "rgba(r,g,b,a)"; null for anything else. A fast path for
// resolveTokenRgba (the common case — the committed tokens are plain hex); any
// other format falls through to the getComputedStyle normalization below.
export function hexToRgba(hex: string | null, alpha: number) {
  const m = String(hex || '')
    .trim()
    .match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/i);
  if (!m) return null;
  let h = m[1];
  if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
  const n = parseInt(h, 16);
  return 'rgba(' + ((n >> 16) & 255) + ',' + ((n >> 8) & 255) + ',' + (n & 255) + ',' + alpha + ')';
}

// Parse a computed CSS color string ("rgb(r, g, b)" / "rgba(r, g, b, a)", also
// the space/slash form "rgb(r g b / a)") into {r, g, b, a}; null when it isn't
// an rgb()/rgba() string. getComputedStyle normalizes every color format
// (named, oklch(), color-mix()) to one of these, so this is all the parsing
// resolveTokenRgba needs. Pure: node-tested.
export function parseRgb(str: string | null) {
  const m = String(str || '')
    .trim()
    .match(/^rgba?\(([^)]+)\)$/i);
  if (!m) return null;
  const parts = m[1]
    .replace(/\//g, ' ')
    .split(/[\s,]+/)
    .filter(Boolean);
  if (parts.length < 3) return null;
  const r = parseFloat(parts[0]),
    g = parseFloat(parts[1]),
    b = parseFloat(parts[2]);
  if (isNaN(r) || isNaN(g) || isNaN(b)) return null;
  let a = parts.length >= 4 ? parseFloat(parts[3]) : 1;
  if (isNaN(a)) a = 1;
  return { r: Math.round(r), g: Math.round(g), b: Math.round(b), a: a };
}

// A color no real design token ever resolves to. We prime the probe with it
// before assigning the token value: a real browser silently REJECTS an invalid
// `style.color = value` assignment (leaving the probe's inherited/prior color),
// so getComputedStyle would then hand back a valid rgb() of the WRONG color and
// we'd paint it. If the sentinel survives the assignment, the browser rejected
// the value — the token is unresolvable, not "inherited-and-fine".
const TOKEN_PROBE_SENTINEL = 'rgb(1, 2, 3)';

// Resolve a token value (any CSS color) to "rgba(r,g,b,a)" at the given alpha,
// composing any alpha the token itself carries. The hex fast path covers the
// committed tokens; anything else (oklch(), color-mix(), a named color) is
// normalized to rgb()/rgba() by getComputedStyle on a throwaway element. Null
// when the value is empty or unresolvable — the caller warns and keeps the
// fallback instead of silently painting the dark palette into a light theme.
export function resolveTokenRgba(value: string | null, alpha: number) {
  if (value == null || value === '') return null;
  const fast = hexToRgba(value, alpha);
  if (fast) return fast;
  if (typeof document === 'undefined' || typeof document.createElement !== 'function') return null;
  const host = document.body || document.documentElement;
  if (!host || typeof host.appendChild !== 'function') return null;
  const probe = document.createElement('span');
  probe.style.color = TOKEN_PROBE_SENTINEL; // detect a rejected assignment (below)
  probe.style.color = value;
  host.appendChild(probe);
  const computed = window.getComputedStyle(probe).color || '';
  host.removeChild(probe);
  const c = parseRgb(computed);
  if (!c) return null;
  // The assignment was rejected — the probe still carries the sentinel, so
  // `value` never took. Treat as unresolvable (the caller warns + keeps the
  // fallback) rather than painting the sentinel or an inherited color.
  if (c.r === 1 && c.g === 2 && c.b === 3) return null;
  // A paint color that resolves to fully transparent (e.g. the token computes
  // to `transparent` / rgba(0,0,0,0)) is a bug, not a success — an invisible
  // lane band/edge. Treat it as unresolvable too so the visible fallback holds.
  if (c.a === 0) return null;
  return 'rgba(' + c.r + ',' + c.g + ',' + c.b + ',' + alpha * c.a + ')';
}

// One warn per broken token name across the process. refreshPalette re-runs on
// every theme toggle AND every prefs-driven repaint (Settings changes), so a
// persistently unresolvable token would otherwise re-warn on each — dedupe it
// to a single breadcrumb.
const warnedTokens = typeof Set === 'function' ? new Set() : null;

// Re-resolve the canvas palette from the live tokens (tokens.css). Solid entries map 1:1 to a
// custom property; translucent ones derive from a token plus an alpha, the older take's from
// --chart-older-take-alpha. Any unreadable token keeps its current value.
export function refreshPalette() {
  if (typeof document === 'undefined' || typeof window.getComputedStyle !== 'function') return;
  const cs = window.getComputedStyle(document.documentElement);
  function token(name: string) {
    const v = (cs.getPropertyValue(name) || '').trim();
    return v || null;
  }
  function size(name: string, fallback: number) {
    const v = parseFloat(token(name) || '');
    return isFinite(v) && v > 0 ? v : fallback;
  }
  STROKE.line = size('--chart-line', STROKE.line);
  STROKE.playhead = size('--chart-playhead', STROKE.playhead);
  const older = size('--chart-older-take-alpha', 0.45);
  const solid: Partial<Record<keyof typeof TL, string>> = {
    bg: '--surface-0',
    grid: '--va-line',
    axisText: '--text-3',
    laneLabel: '--text-2',
    cursor: '--text-1',
    pitch: '--metric-pitch-line',
    disp: '--metric-resonance-line',
    bandEdge: '--text-3',
    bandText: '--text-3',
    wordBg: '--surface-2',
    wordText: '--text-2',
    wordCurrentText: '--text-1',
    inside: '--status-in-ink',
    outside: '--status-out-ink',
  };
  (Object.keys(solid) as Array<keyof typeof TL>).forEach(function (key) {
    const v = token(solid[key]!);
    if (v) TL[key] = v;
  });
  const translucent: Partial<Record<keyof typeof TL, [string, number]>> = {
    pitchOlder: ['--metric-pitch-line', older],
    dispOlder: ['--metric-resonance-line', older],
    band: ['--band-lane', 1],
    wave: ['--text-3', 0.5],
    wordCurrent: ['--accent-fill', 0.22],
  };
  (Object.keys(translucent) as Array<keyof typeof TL>).forEach(function (key) {
    const tokenName = translucent[key]![0];
    const raw = token(tokenName);
    const v = resolveTokenRgba(raw, translucent[key]![1]);
    if (v) {
      TL[key] = v;
    } else if (raw && !(warnedTokens && warnedTokens.has(tokenName))) {
      // A token that IS present but doesn't resolve (an unparseable color, or
      // one that computes to fully transparent) used to silently keep the dark
      // fallback, stranding a mixed-theme canvas with no signal — leave a
      // breadcrumb instead (the fallback still holds, so the canvas draws), once
      // per token so a Settings-driven refresh storm doesn't spam it. An ABSENT
      // token (empty value — e.g. no stylesheet in a test context) stays silent;
      // the drift test guards a genuinely dropped token, so a warn here would
      // just be noise.
      if (warnedTokens) warnedTokens.add(tokenName);
      console.warn(
        'timeline palette: token ' +
          tokenName +
          ' ("' +
          raw +
          '") did not ' +
          'resolve to a color; keeping the fallback ' +
          TL[key]
      );
    }
  });
}
