/*
 * The canvas palette the Studio timeline and Compare draw with (timeline.ts, compare.ts). A canvas
 * cannot read `var()`, so refreshPalette resolves each entry from the live design tokens.
 */
// Theme palette. The values below are the dark-theme fallbacks (canvas can't
// read `var()` directly); refreshPalette() re-resolves every entry from the
// live design tokens so the canvas follows data-theme like the rest of the
// page instead of staying pinned dark inside the light theme.
export const TL = {
  bg: "#0E1014",
  grid: "rgba(125,134,153,0.18)",
  axisText: "#7D8699", // keep in sync with --fog-2 (dark) in tokens.css
  laneLabel: "#9AA1B1",
  cursor: "#F2B33D", // amber playhead (prototype) — red read as an error state
  pitch: "#F2B33D",
  disp: "#3FD8A4", // mint — the on-target colour, not the waveform's azure
  takeA: "#F2B33D",
  takeB: "#5AA0E6",
  band: "rgba(63,216,164,0.10)",
  bandEdge: "#948f9c", // --text-3 (dark)
  bandText: "#4FE0AE", // keep in sync with --mint-ink (dark)
  wave: "rgba(90,160,230,0.30)",
  wordBg: "rgba(242,179,61,0.08)",
  wordBorder: "rgba(242,179,61,0.20)",
  wordText: "#9AA1B1",
};

// "#rgb"/"#rrggbb" -> "rgba(r,g,b,a)"; null for anything else. A fast path for
// resolveTokenRgba (the common case — the committed tokens are plain hex); any
// other format falls through to the getComputedStyle normalization below.
export function hexToRgba(hex: string | null, alpha: number) {
  var m = String(hex || "").trim().match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/i);
  if (!m) return null;
  var h = m[1];
  if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
  var n = parseInt(h, 16);
  return "rgba(" + ((n >> 16) & 255) + "," + ((n >> 8) & 255) + "," + (n & 255) + "," + alpha + ")";
}

// Parse a computed CSS colour string ("rgb(r, g, b)" / "rgba(r, g, b, a)", also
// the space/slash form "rgb(r g b / a)") into {r, g, b, a}; null when it isn't
// an rgb()/rgba() string. getComputedStyle normalizes every colour format
// (named, oklch(), color-mix()) to one of these, so this is all the parsing
// resolveTokenRgba needs. Pure: node-tested.
export function parseRgb(str: string | null) {
  var m = String(str || "").trim().match(/^rgba?\(([^)]+)\)$/i);
  if (!m) return null;
  var parts = m[1].replace(/\//g, " ").split(/[\s,]+/).filter(Boolean);
  if (parts.length < 3) return null;
  var r = parseFloat(parts[0]), g = parseFloat(parts[1]), b = parseFloat(parts[2]);
  if (isNaN(r) || isNaN(g) || isNaN(b)) return null;
  var a = parts.length >= 4 ? parseFloat(parts[3]) : 1;
  if (isNaN(a)) a = 1;
  return { r: Math.round(r), g: Math.round(g), b: Math.round(b), a: a };
}

// A colour no real design token ever resolves to. We prime the probe with it
// before assigning the token value: a real browser silently REJECTS an invalid
// `style.color = value` assignment (leaving the probe's inherited/prior colour),
// so getComputedStyle would then hand back a valid rgb() of the WRONG colour and
// we'd paint it. If the sentinel survives the assignment, the browser rejected
// the value — the token is unresolvable, not "inherited-and-fine".
var TOKEN_PROBE_SENTINEL = "rgb(1, 2, 3)";

// Resolve a token value (any CSS colour) to "rgba(r,g,b,a)" at the given alpha,
// composing any alpha the token itself carries. The hex fast path covers the
// committed tokens; anything else (oklch(), color-mix(), a named colour) is
// normalized to rgb()/rgba() by getComputedStyle on a throwaway element. Null
// when the value is empty or unresolvable — the caller warns and keeps the
// fallback instead of silently painting the dark palette into a light theme.
export function resolveTokenRgba(value: string | null, alpha: number) {
  if (value == null || value === "") return null;
  var fast = hexToRgba(value, alpha);
  if (fast) return fast;
  if (typeof document === "undefined" || typeof document.createElement !== "function") return null;
  var host = document.body || document.documentElement;
  if (!host || typeof host.appendChild !== "function") return null;
  var probe = document.createElement("span");
  probe.style.color = TOKEN_PROBE_SENTINEL; // detect a rejected assignment (below)
  probe.style.color = value;
  host.appendChild(probe);
  var computed = (window.getComputedStyle(probe).color || "");
  host.removeChild(probe);
  var c = parseRgb(computed);
  if (!c) return null;
  // The assignment was rejected — the probe still carries the sentinel, so
  // `value` never took. Treat as unresolvable (the caller warns + keeps the
  // fallback) rather than painting the sentinel or an inherited colour.
  if (c.r === 1 && c.g === 2 && c.b === 3) return null;
  // A paint colour that resolves to fully transparent (e.g. the token computes
  // to `transparent` / rgba(0,0,0,0)) is a bug, not a success — an invisible
  // lane band/edge. Treat it as unresolvable too so the visible fallback holds.
  if (c.a === 0) return null;
  return "rgba(" + c.r + "," + c.g + "," + c.b + "," + alpha * c.a + ")";
}

// One warn per broken token name across the process. refreshPalette re-runs on
// every theme toggle AND every prefs-driven repaint (Settings changes), so a
// persistently unresolvable token would otherwise re-warn on each — dedupe it
// to a single breadcrumb.
var warnedTokens = (typeof Set === "function") ? new Set() : null;

// Re-resolve the canvas palette from the live tokens (tokens.css). Solid
// entries map 1:1 to a custom property; translucent ones derive from a token
// plus a fixed alpha. Any unreadable token keeps its current value.
export function refreshPalette() {
  if (typeof document === "undefined" || typeof window.getComputedStyle !== "function") return;
  var cs = window.getComputedStyle(document.documentElement);
  function token(name: string) {
    var v = (cs.getPropertyValue(name) || "").trim();
    return v || null;
  }
  var solid: Partial<Record<keyof typeof TL, string>> = {
    bg: "--ink",
    axisText: "--fog-2",
    laneLabel: "--fog",
    cursor: "--amber-fill",
    pitch: "--amber-ink",
    disp: "--mint",
    takeA: "--amber-ink",
    takeB: "--azure",
    bandText: "--mint-ink",
    bandEdge: "--text-3",
    wordText: "--fog",
  };
  (Object.keys(solid) as Array<keyof typeof TL>).forEach(function (key) {
    var v = token(solid[key]!);
    if (v) TL[key] = v;
  });
  var translucent: Partial<Record<keyof typeof TL, [string, number]>> = {
    grid: ["--fog-2", 0.18],
    band: ["--mint", 0.1],
    wave: ["--azure", 0.3],
    wordBg: ["--amber-fill", 0.08],
    wordBorder: ["--amber-fill", 0.2],
  };
  (Object.keys(translucent) as Array<keyof typeof TL>).forEach(function (key) {
    var tokenName = translucent[key]![0];
    var raw = token(tokenName);
    var v = resolveTokenRgba(raw, translucent[key]![1]);
    if (v) {
      TL[key] = v;
    } else if (raw && !(warnedTokens && warnedTokens.has(tokenName))) {
      // A token that IS present but doesn't resolve (an unparseable colour, or
      // one that computes to fully transparent) used to silently keep the dark
      // fallback, stranding a mixed-theme canvas with no signal — leave a
      // breadcrumb instead (the fallback still holds, so the canvas draws), once
      // per token so a Settings-driven refresh storm doesn't spam it. An ABSENT
      // token (empty value — e.g. no stylesheet in a test context) stays silent;
      // the drift test guards a genuinely dropped token, so a warn here would
      // just be noise.
      if (warnedTokens) warnedTokens.add(tokenName);
      console.warn(
        "timeline palette: token " + tokenName + ' ("' + raw + '") did not '
        + "resolve to a colour; keeping the fallback " + TL[key]
      );
    }
  });
}
