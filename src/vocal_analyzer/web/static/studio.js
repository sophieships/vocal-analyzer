/*
 * Studio (Analyze) results renderer — the verdict-first redesign.
 *
 * Renders, from one analysis result blob, into the Analyze surface:
 *   #studio-top   — verdict headline + three key numbers + anchored spectrum
 *   #studio-bays  — family-grouped patch-bay metrics + an evidence legend
 * Vowel charts (server SVGs) are delegated to summary.js' renderVowelCharts.
 *
 * Resonance is led by formant dispersion in Hz (canonical default), VTL is
 * "derived from dispersion", and F1/F2/F3 are detail — matching the metric
 * policy (§4). DOM is built with createElement/textContent (security hook).
 */
(function () {
  "use strict";

  // ── DOM helpers ───────────────────────────────────────────────────────────
  function el(tag, opts) {
    var node = document.createElement(tag);
    opts = opts || {};
    if (opts.class) node.className = opts.class;
    if (opts.text != null) node.textContent = String(opts.text);
    if (opts.attrs) Object.keys(opts.attrs).forEach(function (k) { node.setAttribute(k, opts.attrs[k]); });
    if (opts.style) node.setAttribute("style", opts.style);
    if (opts.title) node.title = opts.title;
    (opts.children || []).forEach(function (c) { if (c) node.appendChild(c); });
    return node;
  }
  function svgEl(tag, attrs) {
    var n = document.createElementNS("http://www.w3.org/2000/svg", tag);
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    return n;
  }
  function clear(node) { if (node) while (node.firstChild) node.removeChild(node.firstChild); }

  function byKey(metrics, key) {
    for (var i = 0; i < metrics.length; i++) if (metrics[i].key === key) return metrics[i];
    return null;
  }

  // ── evidence dots ──────────────────────────────────────────────────────────
  var EVIDENCE = {
    "externally anchored": { cls: "ev-anchored", label: "Externally anchored" },
    "continuity-tested": { cls: "ev-continuity", label: "Continuity-tested" },
    "descriptive only": { cls: "ev-descriptive", label: "Descriptive" },
    experimental: { cls: "ev-perception", label: "Experimental" },
    "externally validated perception": { cls: "ev-perception", label: "Validated perception" },
  };
  function evidenceDot(metric) {
    var status = metric.extras && metric.extras.evidence_status;
    var tier = status && status.tier;
    var def = tier && EVIDENCE[tier];
    if (!def) return null;
    return el("span", { class: "ev " + def.cls, attrs: { "aria-hidden": "true" }, title: def.label });
  }

  // ── verdict ────────────────────────────────────────────────────────────────
  function lean(c) {
    if (c === "masculine") return "masculine-leaning";
    if (c === "feminine") return "feminine-leaning";
    if (c === "androgynous") return "androgynous";
    return null;
  }
  function cap(s) { return s.charAt(0).toUpperCase() + s.slice(1); }

  function verdictText(metrics) {
    var pc = (byKey(metrics, "f0") || {}).classification;
    var rc = (byKey(metrics, "formant_dispersion") || {}).classification;
    var parts = [];
    if (lean(pc)) parts.push(lean(pc) + " pitch");
    if (lean(rc)) parts.push(lean(rc) + " resonance");
    if (!parts.length) return "Tracking your voice — gender coding is off.";
    return cap(parts.join(", ")) + ".";
  }

  function genderCodingOn(metrics) {
    return !!((byKey(metrics, "f0") || {}).classification || (byKey(metrics, "formant_dispersion") || {}).classification);
  }

  // ── key numbers (median F0 / formant dispersion / expressiveness) ──────────
  var KEY_NUMBERS = [
    { key: "f0", label: "Median pitch" },
    { key: "formant_dispersion", label: "Resonance · formant disp." },
    { key: "pitch_expressiveness", label: "Expressiveness" },
  ];

  function keyNumber(metric, label) {
    var value = metric ? metric.formatted_value : "—";
    var children = [
      el("div", { class: "text-fog2 text-xs font-600 tracking-wide", text: label }),
      el("div", { class: "mono text-[1.8rem] font-600 mt-1", text: value }),
    ];
    if (metric && metric.classification) {
      children.push(el("div", { class: "text-xs mt-1 text-fog2", text: metric.classification }));
    }
    return el("div", { children: children });
  }

  // ── anchored perception spectrum (pitch + dispersion) ──────────────────────
  function spectrumRow(label, metric, range) {
    // range: {masculine:{low,high}, androgynous:{...}, feminine:{...}, unit}
    var lo = range.masculine.low, hi = range.feminine.high;
    var span = hi - lo || 1;
    function pos(v) { return Math.max(0, Math.min(100, ((v - lo) / span) * 100)); }
    var value = metric ? metric.value : null;

    var track = el("div", { class: "spec", style: "position:relative" });
    var wrap = el("div", { class: "relative", style: "position:relative; height:9px", children: [track] });
    // zone boundary ticks + labels (androgynous band edges)
    [
      { v: range.androgynous.low, t: "andro" },
      { v: range.feminine.low, t: "fem" },
    ].forEach(function (edge) {
      wrap.appendChild(el("div", { style: "position:absolute; top:-2px; bottom:-2px; width:1px; background:var(--line-2); left:" + pos(edge.v) + "%" }));
    });
    if (value != null) {
      var mark = el("div", { class: "spec-mark", style: "left:" + pos(value) + "%" });
      var cap = el("div", { class: "spec-cap", style: "left:" + pos(value) + "%", text: metric.formatted_value });
      wrap.appendChild(mark);
      wrap.appendChild(cap);
    }
    return el("div", {
      class: "mb-7",
      children: [
        el("div", { class: "flex justify-between text-xs text-fog2 mb-7", children: [
          el("span", { text: label }),
          el("span", { class: "mono", text: metric ? metric.formatted_value : "—" }),
        ] }),
        wrap,
        el("div", { class: "flex justify-between text-[.6rem] text-fog2 mt-2", children: [
          el("span", { text: "masculine" }),
          el("span", { text: "androgynous" }),
          el("span", { text: "feminine" }),
        ] }),
      ],
    });
  }

  function renderTop(result) {
    var top = document.getElementById("studio-top");
    if (!top) return;
    clear(top);
    var metrics = (result.metrics || []).filter(Boolean);
    var ranges = result.ranges || {};

    var keyCells = KEY_NUMBERS.map(function (k) { return keyNumber(byKey(metrics, k.key), k.label); });

    var pill = el("span", {
      class: "mini-toggle" + (genderCodingOn(metrics) ? "" : " off"),
      title: "Gender coding — change it in Settings",
      children: [el("span", { class: "dotx" }), document.createTextNode("Gender coding")],
    });

    var spectrumRows = [];
    if (ranges.pitch) spectrumRows.push(spectrumRow("Pitch (F0)", byKey(metrics, "f0"), ranges.pitch));
    if (ranges.formant_dispersion) {
      spectrumRows.push(spectrumRow("Resonance · formant dispersion", byKey(metrics, "formant_dispersion"), ranges.formant_dispersion));
    }

    top.classList.remove("hidden");
    top.appendChild(el("section", {
      class: "reveal pt-8 pb-7",
      attrs: { "data-block": "verdict" },
      children: [
        el("p", { class: "kicker mb-3", text: "Reading · this take" }),
        el("h2", { class: "text-[1.6rem] leading-tight font-700 tracking-tight", text: verdictText(metrics) }),
        el("div", { class: "score grid grid-cols-1 sm:grid-cols-3 gap-y-6 mt-6", children: keyCells }),
      ],
    }));
    top.appendChild(el("section", {
      class: "reveal rule pt-7 pb-8",
      attrs: { "data-block": "spectrum" },
      children: [
        el("div", { class: "flex items-center justify-between mb-8", children: [
          el("p", { class: "kicker", text: "Perception spectrum" }),
          pill,
        ] }),
        el("div", { children: spectrumRows }),
        el("p", { class: "text-[.62rem] text-fog2 mt-2", text: "Reference overlay, not a verdict — acoustic cues correlate with, but don't determine, perceived gender." }),
      ],
    }));
  }

  // ── family patch-bays ──────────────────────────────────────────────────────
  // Recording metadata (the "Other" family — duration, sample rate, frame
  // counts) isn't shown as a metric bay; only the four vocal families are.
  var FAMILY_ORDER = ["Pitch", "Resonance", "Weight & quality", "Spectral & sibilants"];

  // Fallback family/default-by-key, mirroring the registry taxonomy, used when a
  // metric lacks the server-supplied `family` field — i.e. sessions analyzed
  // before the registry started tagging families. New analyses carry their own.
  var FALLBACK_FAMILY = {
    f0: "Pitch", f0_tilt_coherence: "Pitch", pitch_expressiveness: "Pitch",
    f0_distribution: "Pitch", pitch_range: "Pitch", pitch_dynamism_quotient: "Pitch",
    percentage_voiced: "Pitch",
    formant_dispersion: "Resonance", vtl_cm: "Resonance", f1_median: "Resonance",
    f2_median: "Resonance", f3_median: "Resonance", f4_median: "Resonance",
    formant_ceiling_hz: "Resonance", per_vowel_coverage: "Resonance",
    hnr_db: "Weight & quality", cpps_db: "Weight & quality",
    voice_quality: "Weight & quality", voice_quality_perception: "Weight & quality",
    jitter_local: "Weight & quality", shimmer_local: "Weight & quality",
    alpha_ratio: "Spectral & sibilants", hammarberg_index: "Spectral & sibilants",
    spectral_slope: "Spectral & sibilants", sibilant_cog: "Spectral & sibilants",
    sibilant_spread: "Spectral & sibilants", sibilant_skewness: "Spectral & sibilants",
    sibilant_kurtosis: "Spectral & sibilants",
  };
  var FALLBACK_DEFAULT = {
    Pitch: "f0", Resonance: "formant_dispersion",
    "Weight & quality": "hnr_db", "Spectral & sibilants": "alpha_ratio",
  };
  function familyOf(m) { return m.family || FALLBACK_FAMILY[m.key] || "Other"; }
  function isLead(m) {
    var fam = familyOf(m);
    return m.is_family_default || FALLBACK_DEFAULT[fam] === m.key;
  }
  var CATEGORY_RANK = { primary: 0, coherence: 1, secondary: 2, detail: 3, warning: 9 };

  function metricCell(metric, isLead) {
    var note = null;
    if (metric.key === "formant_dispersion") note = "primary resonance metric";
    else if (metric.key === "vtl_cm") note = "derived from dispersion";
    var children = [
      el("div", { class: "flex items-center gap-1.5", children: [
        el("span", { class: "text-[.6rem] text-fog2 tracking-wide truncate", text: metric.label, title: metric.tooltip || metric.label }),
        evidenceDot(metric),
      ] }),
      el("div", { class: "mono text-[1.05rem] mt-1.5" + (isLead ? " text-amber font-600" : ""), text: metric.formatted_value }),
    ];
    if (note) children.push(el("div", { class: "text-[.55rem] text-fog2 mt-1", text: note }));
    return el("div", { class: "cell", children: children });
  }

  function familyMetrics(metrics, family) {
    return metrics
      .filter(function (m) { return familyOf(m) === family && m.category !== "warning"; })
      .sort(function (a, b) {
        var la = isLead(a), lb = isLead(b);
        if (la !== lb) return la ? -1 : 1;
        return (CATEGORY_RANK[a.category] || 5) - (CATEGORY_RANK[b.category] || 5);
      });
  }

  function evidenceLegend() {
    var items = [
      ["ev-anchored", "Externally anchored"],
      ["ev-continuity", "Continuity-tested"],
      ["ev-descriptive", "Descriptive"],
      ["ev-perception", "Validated / experimental"],
    ].map(function (pair) {
      return el("span", { class: "inline-flex items-center gap-1.5 text-[.62rem] text-fog2", children: [
        el("span", { class: "ev " + pair[0] }), document.createTextNode(pair[1]),
      ] });
    });
    return el("section", {
      class: "reveal rule pt-6 pb-8",
      attrs: { "data-block": "evidence_legend" },
      children: [
        el("p", { class: "kicker mb-3", text: "How to read the evidence dots" }),
        el("div", { class: "flex flex-wrap gap-x-6 gap-y-2", children: items }),
      ],
    });
  }

  function renderBays(result) {
    var host = document.getElementById("studio-bays");
    if (!host) return;
    clear(host);
    var metrics = (result.metrics || []).filter(Boolean);

    FAMILY_ORDER.forEach(function (family) {
      var fm = familyMetrics(metrics, family);
      if (!fm.length) return;
      var cells = fm.map(function (m) { return metricCell(m, isLead(m)); });
      host.appendChild(el("section", {
        class: "reveal rule pt-7 pb-6",
        attrs: { "data-block": "patch_bay" },
        children: [
          el("p", { class: "kicker mb-5", text: family }),
          el("div", { class: "bay-wrap", children: [
            el("div", { class: "bay grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5", children: cells }),
          ] }),
        ],
      }));
    });
    host.appendChild(evidenceLegend());
  }

  // ── public entry point ─────────────────────────────────────────────────────
  function renderStudio(result) {
    renderTop(result);
    renderBays(result);
    if (typeof window.renderVowelCharts === "function") {
      try { window.renderVowelCharts(result); } catch (e) { console.warn("vowel charts failed", e); }
    }
  }

  function clearStudio() {
    var top = document.getElementById("studio-top");
    if (top) { clear(top); top.classList.add("hidden"); }
    clear(document.getElementById("studio-bays"));
  }

  window.VocalAnalyzerStudio = { render: renderStudio, clear: clearStudio };
})();
