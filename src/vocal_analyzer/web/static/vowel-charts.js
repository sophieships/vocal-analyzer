/*
 * Vowel panels for the Studio detail pane — client-rendered from the
 * per-vowel analysis data (prototype: clean per-class clusters + labeled
 * bars), replacing the dense server-SVG scatter.
 *
 * Pure layout models (vowelSpaceModel / vowelBarsModel) attach to
 * root.vaVowelLogic so Node can test the scales, ordering, and point capping
 * without a DOM (like *-logic.js); the SVG renderer lives alongside and only
 * runs in the browser. Colors resolve from the design tokens via var(), so
 * both themes work without JS theme plumbing.
 */
(function (root) {
  "use strict";

  // Bars read back-to-front (u · o · a · e · i), mid-central (ə) last when
  // detected. Glyph + tone per IPA-ish class.
  var VOWEL_ORDER = ["close-back", "mid-back", "open", "mid-front", "close-front", "mid-central"];
  var VOWEL_GLYPH = {
    "close-back": "u",
    "mid-back": "o",
    open: "a",
    "mid-front": "e",
    "close-front": "i",
    "mid-central": "ə",
  };
  var VOWEL_TONE = {
    "close-front": "f1",
    "mid-front": "f2",
    open: "f3",
    "mid-back": "azure",
    "close-back": "mint",
    "mid-central": "fog-2",
  };

  // Display windows (Hz); values clamp to the window edges. The F1/F2 space
  // windows match the old server scatter, but two prototype-parity flips are
  // deliberate: the x-axis is un-reversed (front/high-F2 on the RIGHT, per
  // the "front →" margin label) and bars scale from 0 Hz rather than the
  // old 800 Hz baseline (heights are proportional to F2, not to F2−800).
  var F2_WINDOW = { low: 800, high: 2800 };
  var F1_WINDOW = { low: 200, high: 900 };
  var BARS_F2_MAX = 2400;
  var POINT_CAP = 30; // most-stable segments win — articulation, not noise

  function clamp01(v) {
    return Math.max(0, Math.min(1, v));
  }
  function fx(f2) {
    return clamp01((f2 - F2_WINDOW.low) / (F2_WINDOW.high - F2_WINDOW.low));
  }
  function fy(f1) {
    return clamp01((f1 - F1_WINDOW.low) / (F1_WINDOW.high - F1_WINDOW.low));
  }

  function orderIndex(vowelClass) {
    var i = VOWEL_ORDER.indexOf(vowelClass);
    return i === -1 ? VOWEL_ORDER.length : i;
  }

  // Vowel space (F1 × F2) -> per-class clusters in 0–1 plot fractions
  // (x: back→front, y: close→open), capped to the most stable segments.
  function vowelSpaceModel(segments, summaries) {
    var byClass = {};
    (segments || []).forEach(function (seg) {
      if (!seg || seg.f1 == null || seg.f2 == null || !VOWEL_GLYPH[seg.vowel_class]) return;
      (byClass[seg.vowel_class] = byClass[seg.vowel_class] || []).push(seg);
    });
    var medians = {};
    (summaries || []).forEach(function (s) {
      if (s && s.f1_median != null && s.f2_median != null) medians[s.vowel_class] = s;
    });
    var classes = Object.keys(byClass).sort(function (a, b) {
      return orderIndex(a) - orderIndex(b);
    });
    return classes.map(function (cls) {
      var segs = byClass[cls].slice().sort(function (a, b) {
        return (b.stability_score || 0) - (a.stability_score || 0);
      }).slice(0, POINT_CAP);
      var summary = medians[cls];
      // Median anchor: the summary's class median when present, else the
      // mean of the plotted points (legacy payloads without summaries).
      var mx;
      var my;
      if (summary) {
        mx = fx(summary.f2_median);
        my = fy(summary.f1_median);
      } else {
        var sx = 0;
        var sy = 0;
        segs.forEach(function (s) { sx += fx(s.f2); sy += fy(s.f1); });
        mx = sx / segs.length;
        my = sy / segs.length;
      }
      return {
        vowelClass: cls,
        glyph: VOWEL_GLYPH[cls],
        label: VOWEL_GLYPH[cls] + " (" + cls + ")",
        tone: VOWEL_TONE[cls],
        median: { x: mx, y: my },
        points: segs.map(function (s) { return { x: fx(s.f2), y: fy(s.f1) }; }),
      };
    });
  }

  // Per-vowel F2 bars -> ordered u·o·a·e·i(·ə) with 0–1 height fractions.
  function vowelBarsModel(summaries) {
    var rows = (summaries || []).filter(function (s) {
      return s && s.f2_median != null && VOWEL_GLYPH[s.vowel_class];
    }).slice().sort(function (a, b) {
      return orderIndex(a.vowel_class) - orderIndex(b.vowel_class);
    });
    return rows.map(function (s) {
      return {
        vowelClass: s.vowel_class,
        glyph: VOWEL_GLYPH[s.vowel_class],
        tone: VOWEL_TONE[s.vowel_class],
        f2: Math.round(s.f2_median),
        frac: clamp01(s.f2_median / BARS_F2_MAX),
        count: s.count != null ? s.count : null,
      };
    });
  }

  root.vaVowelLogic = {
    VOWEL_ORDER: VOWEL_ORDER,
    VOWEL_GLYPH: VOWEL_GLYPH,
    POINT_CAP: POINT_CAP,
    vowelSpaceModel: vowelSpaceModel,
    vowelBarsModel: vowelBarsModel,
  };

  // ── browser-only SVG renderer ──────────────────────────────────────────────
  if (typeof document === "undefined") return;

  var SVG_NS = "http://www.w3.org/2000/svg";

  function svgEl(tag, attrs, text) {
    var node = document.createElementNS(SVG_NS, tag);
    Object.keys(attrs || {}).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    if (text != null) node.textContent = String(text);
    return node;
  }
  function tone(name) {
    return "var(--" + name + ")";
  }

  // Plot frame shared by both panels (matches the prototype geometry).
  var W = 420;
  var H = 300;
  var PX0 = 40;
  var PX1 = 410;
  var PY0 = 20;
  var PY1 = 270;

  function renderVowelSpace(host, model) {
    while (host.firstChild) host.removeChild(host.firstChild);
    var svg = svgEl("svg", { viewBox: "0 0 " + W + " " + H, class: "w-full", "aria-label": "Vowel space, F1 by F2" });
    svg.style.height = "auto";
    // margin axis labels
    var xl = svgEl("text", { class: "lane-label", x: (PX0 + PX1) / 2, y: H - 4, "text-anchor": "middle" }, "F2 (Hz) · front →");
    var yl = svgEl("text", {
      class: "lane-label", x: 10, y: (PY0 + PY1) / 2,
      transform: "rotate(-90 10 " + (PY0 + PY1) / 2 + ")", "text-anchor": "middle",
    }, "F1 (Hz) · open ↓");
    svg.appendChild(xl);
    svg.appendChild(yl);
    var frame = svgEl("g", { stroke: "var(--line)", "stroke-width": "1" });
    frame.appendChild(svgEl("line", { x1: PX0, y1: PY0, x2: PX0, y2: PY1 }));
    frame.appendChild(svgEl("line", { x1: PX0, y1: PY1, x2: PX1, y2: PY1 }));
    svg.appendChild(frame);

    model.forEach(function (cluster) {
      var fill = tone(cluster.tone);
      cluster.points.forEach(function (p) {
        svg.appendChild(svgEl("circle", {
          cx: (PX0 + p.x * (PX1 - PX0)).toFixed(1),
          cy: (PY0 + p.y * (PY1 - PY0)).toFixed(1),
          r: "2.4",
          fill: fill,
          opacity: "0.45",
        }));
      });
      svg.appendChild(svgEl("text", {
        x: (PX0 + cluster.median.x * (PX1 - PX0)).toFixed(1),
        y: (PY0 + cluster.median.y * (PY1 - PY0) - 14).toFixed(1),
        "text-anchor": "middle",
        "font-size": "9",
        "font-family": "var(--font-mono)",
        fill: "var(--chalk)",
      }, cluster.label));
    });
    host.appendChild(svg);
  }

  function renderVowelBars(host, model) {
    while (host.firstChild) host.removeChild(host.firstChild);
    var svg = svgEl("svg", { viewBox: "0 0 " + W + " " + H, class: "w-full", "aria-label": "Per-vowel resonance, F2 by vowel" });
    svg.style.height = "auto";
    var baseY = 260;
    svg.appendChild(svgEl("line", { x1: PX0, y1: baseY, x2: PX1, y2: baseY, stroke: "var(--line)", "stroke-width": "1" }));
    var n = model.length;
    if (!n) {
      host.appendChild(svg);
      return;
    }
    var x0 = 50;
    var gap = 14;
    var bw = (PX1 - x0 - gap * (n - 1)) / n;
    var maxH = 210;
    model.forEach(function (bar, i) {
      var h = bar.frac * maxH;
      var x = x0 + i * (bw + gap);
      var y = baseY - h;
      svg.appendChild(svgEl("rect", {
        x: x.toFixed(1), y: y.toFixed(1), width: bw.toFixed(1), height: h.toFixed(1),
        rx: "3", fill: tone(bar.tone), opacity: "0.8",
      }));
      svg.appendChild(svgEl("text", {
        x: (x + bw / 2).toFixed(1), y: (y - 6).toFixed(1), "text-anchor": "middle",
        "font-size": "9", "font-family": "var(--font-mono)", fill: "var(--fog)",
      }, bar.f2));
      svg.appendChild(svgEl("text", {
        x: (x + bw / 2).toFixed(1), y: "276", "text-anchor": "middle",
        "font-size": "10", "font-family": "var(--font-mono)", fill: "var(--chalk)",
      }, bar.glyph));
    });
    host.appendChild(svg);
  }

  function panelParts() {
    return {
      grid: document.getElementById("vowel-charts-grid"),
      spacePanel: document.getElementById("vowel-space-panel"),
      barsPanel: document.getElementById("vowel-bars-panel"),
      spaceHost: document.getElementById("vowel-space-host"),
      barsHost: document.getElementById("vowel-bars-host"),
    };
  }
  function empty(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  // Entry point: render both panels from one result blob; hide what has no
  // data (no chart, no panel — same contract as the old cards). The hosts are
  // emptied and hidden BEFORE rendering, so a mid-render exception (caught by
  // studio.js) can never leave the previous recording's charts on screen
  // under a new session's verdict.
  function render(result) {
    var parts = panelParts();
    if (!parts.grid || !parts.spacePanel || !parts.barsPanel || !parts.spaceHost || !parts.barsHost) {
      console.warn("vowel chart panels missing from the document; skipping render");
      return;
    }
    clearCharts();

    var analysis = result && result.analysis;
    var formants = (analysis && analysis.formants) || {};
    var perVowel = formants.per_vowel || {};
    var spaceModel = vowelSpaceModel(perVowel.vowel_segments, perVowel.vowel_summaries);
    var barsModel = vowelBarsModel(perVowel.vowel_summaries);
    if (!spaceModel.length && !barsModel.length) return;

    parts.grid.classList.remove("hidden");
    if (spaceModel.length) {
      renderVowelSpace(parts.spaceHost, spaceModel);
      parts.spacePanel.hidden = false;
    }
    if (barsModel.length) {
      renderVowelBars(parts.barsHost, barsModel);
      parts.barsPanel.hidden = false;
    }
  }

  // Hide the section AND empty both hosts — the cleared state must be
  // honestly absent, not merely display:none with stale SVG behind it.
  function clearCharts() {
    var parts = panelParts();
    if (parts.grid) parts.grid.classList.add("hidden");
    if (parts.spacePanel) parts.spacePanel.hidden = true;
    if (parts.barsPanel) parts.barsPanel.hidden = true;
    if (parts.spaceHost) empty(parts.spaceHost);
    if (parts.barsHost) empty(parts.barsHost);
  }

  root.VocalAnalyzerVowelCharts = { render: render, clear: clearCharts };
})(typeof window !== "undefined" ? window : globalThis);
