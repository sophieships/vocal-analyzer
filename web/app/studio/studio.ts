import * as L from './studio-logic';
import {el} from '../dom-helpers';
import {HEADLINE_METRICS as KEY_NUMBERS} from '../descriptors';
import {prefs as P} from '../prefs';
import {genderPrefs as G} from '../gender-prefs';
import * as SL from '../settings-logic';
import {readViewState, writeViewState} from '../view-storage';
import * as vowels from './vowel-charts';
import type {AnalysisReport, DocsLinks} from '../application/generated';
import type {Metric, SpectrumRange, Targets, Ranges, StudioReport, Tolerances} from './types';
/*
 * Studio results renderer — the verdict-first redesign.
 *
 * Renders, from one analysis result blob, into the Studio surface (#analyze):
 *   #studio-top   — verdict headline + three key numbers + anchored spectrum
 *   #studio-bays  — an "All metrics" disclosure (open state remembered per
 *                   device) holding the evidence legend and the family-grouped
 *                   patch-bay metrics
 * Vowel panels are delegated to vowel-charts.ts,
 * client-rendered from the per-vowel analysis data.
 *
 * Resonance is led by formant dispersion in Hz (canonical default), VTL is
 * "derived from dispersion", and F1/F2/F3 are detail — matching the metric
 * policy (§4). DOM is built with createElement/textContent (security hook).
 * The branchy pure logic (verdict / family fallback / evidence tier) lives in
 * studio-logic.ts so it is unit-testable without a DOM.
 */


  // ── DOM helpers ───────────────────────────────────────────────────────────
  // Canonical element builder, shared across surfaces (dom-helpers.ts). Aliased
  // so the call sites below stay untouched.
  function clear(node: HTMLElement | null) { if (node) while (node.firstChild) node.removeChild(node.firstChild); }

  // The .reveal entrance animation must never leave a block translucent: if
  // a section animates while the view is hidden (deep-link load, route
  // switch, re-render) the animation can be interrupted and the 'forwards'
  // fill freezes mid-fade. Settle each block by dropping the class once the
  // animation completes — with a timeout fallback for the cases where
  // animationend never fires. After removal the natural styles apply
  // (opacity 1), so a replayed render can't get stuck.
  function settleReveals(root: HTMLElement | null) {
    if (!root || !root.querySelectorAll) return;
    var nodes = root.querySelectorAll(".reveal");
    nodes.forEach(function (node) {
      var settle = function () { node.classList.remove("reveal"); };
      node.addEventListener("animationend", settle, { once: true });
      setTimeout(settle, 900);
    });
  }

  function evidenceDot(metric: Metric) {
    var info = L.evidenceInfo(metric);
    if (!info) return null;
    // role/aria-label + title: the tier is not conveyed by colour alone
    // (WCAG 1.4.1 — UX review N3); the legend above the bays is the key.
    return el("span", {
      class: "ev " + info.cls,
      attrs: { role: "img", "aria-label": "Evidence: " + info.label },
      title: info.label,
    });
  }

  // ── key numbers (median F0 / formant dispersion / expressiveness) ──────────
  // The shared headline list (descriptors.ts) — same metric set and labels as
  // Home's standing-strip channels, mirroring the server's headline keys.

  // The user's resonance display unit (dispersion_hz | vtl_cm). dispersion Hz
  // stays the source of truth; vtl_cm only reshapes the readout's presentation.
  function resonanceUnit() {
    var prefs = P.get();
    return (prefs && prefs.display && prefs.display.resonance_unit) || "dispersion_hz";
  }

  // Big mono value + small unit; Hz rounds to integers (registry decimals
  // carry no meaning at headline size). The classification caption is gone —
  // the verdict sentence above already says where each lead sits. The resonance
  // headline honors display.resonance_unit: dispersion Hz by default, VTL cm
  // (derived, via settings-logic.ts) when the user picks it.
  function keyNumber(metric: Metric | null | undefined, label: string, key: string) {
    var vu = L.splitValueUnit(metric);
      if (key === "formant_dispersion" && resonanceUnit() === "vtl_cm" && SL && metric && metric.value != null) {
      var r = SL.resonanceReading(metric.value, "vtl_cm");
      if (r.value != null) vu = { value: r.value.toFixed(r.digits), unit: r.unit };
    }
    var valueRow = el("div", {
      class: "mt-1.5 mono text-xl font-600",
      text: vu && vu.value !== "" ? vu.value : "—",
    });
    if (vu && vu.unit) {
      valueRow.appendChild(el("span", { class: "text-xs text-fog2 ml-1", text: vu.unit }));
    }
    return el("div", { children: [
      el("div", { class: "kicker", text: label }),
      valueRow,
    ] });
  }

  // ── anchored perception spectrum (pitch + dispersion) ──────────────────────
  function hasBands(range: SpectrumRange | undefined): range is SpectrumRange {
    return !!(range && range.masculine && range.androgynous && range.feminine);
  }

  function spectrumRow(label: string, metric: Metric | null, range: SpectrumRange) {
    var lo = range.masculine.low, hi = range.feminine.high;
    var span = hi - lo || 1;
    function pos(v: number) { return Math.max(0, Math.min(100, ((v - lo) / span) * 100)); }
    var value = metric ? metric.value : null;

    var track = el("div", { class: "spec", style: "position:relative" });
    var wrap = el("div", { style: "position:relative; height:9px", children: [track] });
    [range.androgynous.low, range.feminine.low].forEach(function (edge) {
      wrap.appendChild(el("div", { style: "position:absolute; top:-2px; bottom:-2px; width:1px; background:var(--line-2); left:" + pos(edge) + "%" }));
    });
    if (value != null) {
      wrap.appendChild(el("div", { class: "spec-mark", style: "left:" + pos(value) + "%" }));
      wrap.appendChild(el("div", { class: "spec-cap", style: "left:" + pos(value) + "%", text: metric?.formatted_value }));
    }
    return el("div", {
      class: "mb-7",
      children: [
        el("div", { class: "flex justify-between text-[.62rem] text-fog2 mb-7", children: [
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

  // The verdict subline: computed from the lead metrics' deltas to the user's
  // target bands when available (L.verdictDetail), with inline mono numbers
  // and a ✎ link to Settings targets; the generic practice-loop sentence is
  // the no-targets fallback (tracking-only profile, legacy payloads).
  function verdictSubline(metrics: Metric[], targets?: Targets, tolerances?: Tolerances) {
    var parts = L.verdictDetail(metrics, targets, tolerances);
    if (!parts) {
      return el("p", {
        class: "mt-3 text-fog leading-relaxed",
        text: "Use the target bands as a practice loop, not a judgement. Pitch, resonance, and quality are separated so the next lever is visible at a glance.",
      });
    }
    var p = el("p", { class: "mt-3 text-fog leading-relaxed" });
    parts.forEach(function (part) {
      if (part.mono != null) {
        p.appendChild(el("span", { class: "mono", style: "color:var(--chalk)", text: part.mono }));
      } else if (part.edit) {
        p.appendChild(el("a", {
          class: "edit-pencil",
          text: "✎",
          title: "Edit your target band",
          attrs: { href: "#settings", "aria-label": "Edit your target band in Settings" },
        }));
      } else {
        p.appendChild(document.createTextNode(part.text || ""));
      }
    });
    return p;
  }

  // Headline with the off-target phrase emphasized in amber (works in both
  // themes via --amber-ink), so the lever reads first.
  function verdictHeadline(metrics: Metric[], targets?: Targets, tolerances?: Tolerances) {
    var p = el("p", { class: "text-[1.4rem] leading-snug font-600" });
    L.verdictParts(metrics, targets, tolerances).forEach(function (part) {
      if (part.emphasis) p.appendChild(el("span", { class: "text-amber", text: part.text }));
      else p.appendChild(document.createTextNode(part.text || ""));
    });
    return p;
  }

  function renderTop(result: StudioReport) {
    var top = document.getElementById("studio-top");
    if (!top) return;
    clear(top);
    var metrics = (result.metrics || []).filter(Boolean);
    var ranges = result.ranges || {};

    var keyCells = KEY_NUMBERS.map(function (k) { return keyNumber(L.byKey(metrics, k.key), k.label, k.key); });

    // A real switch: clicking pins gender coding on/off for THIS page
    // (preferences.json surface_display.studio) — it used to be a link to
    // Settings styled like a toggle. Say what the jargon means right here
    // instead of only in Settings (UX review U5). The metrics are already
    // stripped when the effective flag is off, so inference reads the
    // resolved state.
    var codingOn = L.genderCodingOn(metrics);
    var pill = el("button", {
      class: "mini-toggle" + (codingOn ? "" : " off"),
      title: "Gender coding overlays masculine / androgynous / feminine reference ranges. "
        + "Click to turn it " + (codingOn ? "off" : "on") + " for this page; the global default lives in Settings.",
      attrs: {
        type: "button",
        role: "switch",
        "aria-checked": codingOn ? "true" : "false",
        "aria-label": "Gender coding on this page",
      },
      on: { click: function () { toggleGenderCoding(codingOn); } },
      children: [
        el("span", { class: "dotx" }),
        document.createTextNode("Gender coding · " + (codingOn ? "on" : "off")),
      ],
    });

    // Only emit a spectrum row when the range carries all three bands; a
    // malformed range is skipped so it can't abort the verdict + key numbers.
    // With gender coding off the spectrum is withheld entirely — Settings
    // promises "raw values and your own target band only", and these bands
    // ARE the masculine/androgynous/feminine overlay.
    var spectrumRows = [];
    if (codingOn && hasBands(ranges.pitch)) {
      spectrumRows.push(spectrumRow("Pitch (F0)", L.byKey(metrics, "f0"), ranges.pitch));
    }
    if (codingOn && hasBands(ranges.formant_dispersion)) {
      spectrumRows.push(spectrumRow("Resonance · formant dispersion", L.byKey(metrics, "formant_dispersion"), ranges.formant_dispersion));
    }
    // Recording-quality warnings sit under the key numbers they qualify.
    var qualityNotes = L.recordingQualityNotes(metrics);
    var qualityNote = qualityNotes.length ? el("div", {
      class: "mt-6 max-w-md",
      attrs: { "data-block": "recording_quality" },
      children: [
        el("p", { class: "kicker mb-3", text: "Recording quality" }),
        el("ul", { class: "text-xs text-fog2", children: qualityNotes.map(function (note) {
          return el("li", { class: "mt-1", text: note });
        }) }),
      ],
    }) : null;
    var spectrumFootnote = codingOn
      ? "Reference overlay, not a verdict — acoustic cues correlate with, but don't determine, perceived gender."
      : "Reference bands hidden — your own target band still shows on the meters below.";

    top.classList.remove("hidden");
    top.appendChild(el("section", {
      class: "reveal pt-9 pb-9",
      attrs: { "data-block": "verdict" },
      children: [
        el("p", { class: "kicker mb-5", text: "Reading · this take" }),
        el("div", { class: "studio-verdict", children: [
          el("div", { class: "studio-verdict-copy", children: [
            verdictHeadline(metrics, result.targets, result.band_edge_tolerances),
            verdictSubline(metrics, result.targets, result.band_edge_tolerances),
            el("div", { class: "grid grid-cols-2 sm:grid-cols-3 gap-x-4 gap-y-4 mt-6 max-w-md", children: keyCells }),
            qualityNote,
          ] }),
          el("div", { children: [
            el("div", { class: "flex items-center justify-between mb-7 gap-3", children: [
              el("span", { class: "text-fog2 text-xs font-600 tracking-wide uppercase", text: "Perception spectrum" }),
              pill,
            ] }),
            el("div", { children: spectrumRows }),
            el("p", { class: "text-[.62rem] text-fog2 mt-2", text: spectrumFootnote }),
          ] }),
        ] }),
      ],
    }));
  }

  // ── family patch-bays ──────────────────────────────────────────────────────
  var CATEGORY_RANK: Record<string, number> = { primary: 0, coherence: 1, secondary: 2, detail: 3, warning: 9 };

  function metricCell(
    metric: Metric, lead: boolean, targets?: Targets, ranges?: Ranges, tolerances?: Tolerances,
    docsKey: string = metric.key
  ) {
    // Status caption: target-band deltas / descriptive context from the
    // pure logic. The renderer-side notes below cover vtl_cm and legacy
    // PVQD payloads; compactCell's caption wins whenever structured extras
    // exist (the normal case for PVQD).
    var note = null;
    var tone = null;
    var status = L.cellStatus(metric, targets, tolerances);
    if (status) {
      note = status.caption;
      tone = status.tone || null;
    }
    if (metric.key === "vtl_cm") note = "derived from dispersion";
    else if (metric.key === "voice_quality_perception") {
      // Defuse the bare severity number (UX review U3): polarity + boundary.
      note = "predicted listener rating · 0 = typical — not a gender score";
    }

    // The plain-language explanation used to hide in a native title tooltip —
    // undiscoverable and untouchable on mobile (UX review U2). A visible ⓘ
    // toggles it inline; the hover title stays for mouse users. It ends with
    // a link to the metric's page in the user guide, opened in a new tab like
    // the rail's Help link, when the guide has one.
    var help: HTMLDivElement | null = null;
    var infoBtn: HTMLButtonElement | null = null;
    if (metric.tooltip) {
      var docsUrl = Object.hasOwn(docsLinks, docsKey) ? docsLinks[docsKey] : null;
      help = el("div", {
        class: "cell-help text-[.62rem] text-fog2 mt-1.5",
        attrs: { hidden: "" },
        children: [
          document.createTextNode(metric.tooltip),
          docsUrl ? document.createTextNode(" ") : null,
          docsUrl ? el("a", {
            class: "underline underline-offset-2",
            text: "Read more",
            attrs: {
              href: docsUrl,
              target: "_blank",
              rel: "noopener",
              "aria-label": "Read more about " + metric.label + " in the user guide (opens in a new tab)",
            },
          }) : null,
        ],
      });
      infoBtn = el("button", {
        class: "info-btn",
        text: "i",
        attrs: {
          type: "button",
          "aria-expanded": "false",
          "aria-label": "Explain " + metric.label,
          title: "What is this?",
        },
      });
      infoBtn.addEventListener("click", function () {
        var opening = help!.hasAttribute("hidden");
        if (opening) help!.removeAttribute("hidden");
        else help!.setAttribute("hidden", "");
        infoBtn!.setAttribute("aria-expanded", opening ? "true" : "false");
      });
    }

    // Compound cells (distribution / PVQD / coverage / jitter+shimmer) render
    // as smaller mono pieces with dim separators; ordinary metrics get the
    // big mono value + small unit split.
    var compact = L.compactCell(metric);
    var valueRow: HTMLDivElement;
    if (compact) {
      valueRow = el("div", { class: "mt-1.5 mono text-sm font-600" });
      compact.main.forEach(function (piece) {
        if (piece.dim) valueRow.appendChild(el("span", { class: "text-fog2 text-xs", text: piece.text }));
        else valueRow.appendChild(document.createTextNode(piece.text || ""));
      });
      if (compact.caption) note = compact.caption;
    } else {
      var vu = L.splitValueUnit(metric);
      valueRow = el("div", { class: "mt-1.5 flex items-baseline gap-1", children: [
        el("span", {
          class: "mono text-lg font-600" + (lead ? " text-amber" : ""),
          text: vu && vu.value !== "" ? vu.value : "—",
        }),
        vu && vu.unit ? el("span", { class: "text-xs text-fog2", text: vu.unit }) : null,
      ] });
    }

    // Mini target meter under metrics that have a band to be relative to.
    var meterModel = L.cellMeter(metric, targets, ranges);
    var meter = null;
    if (meterModel) {
      meter = el("div", { class: "mm mt-2.5", children: [
        el("span", {
          class: "band",
          style: "left:" + meterModel.bandLeft.toFixed(1) + "%; right:" + (100 - meterModel.bandRight).toFixed(1) + "%",
        }),
        el("span", { class: "val", style: "left:" + meterModel.val.toFixed(1) + "%" }),
      ] });
    }

    var children = [
      el("div", { class: "flex items-center gap-1.5", children: [
        el("span", {
          class: "min-w-0 text-[.6rem] uppercase tracking-wide text-fog2 font-600 break-words hyphens-auto",
          text: L.shortLabelOf(metric),
          title: metric.tooltip || metric.label,
        }),
        evidenceDot(metric),
        infoBtn,
      ] }),
      valueRow,
      meter,
    ];
    if (note) {
      children.push(el("div", {
        class: "text-[.55rem] mt-1" + (tone ? "" : " text-fog2"),
        style: tone ? "color:var(--" + tone + ")" : undefined,
        text: note,
      }));
    }
    if (help) children.push(help);
    return el("div", { class: "cell", children: children });
  }

  function familyMetrics(metrics: Metric[], family: string) {
    return metrics
      .filter(function (m) {
        return L.familyOf(m) === family && m.category !== "warning" && !L.isUnmeasured(m);
      })
      .sort(function (a, b) {
        var la = L.isLead(a), lb = L.isLead(b);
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

  // Whether this viewer last left the full metric list open. Per device,
  // like the library rail's collapse.
  var ALL_METRICS_OPEN_KEY = "va-studio-all-metrics-open";

  function renderBays(result: StudioReport) {
    const host = document.getElementById("studio-bays");
    if (!host) return;
    clear(host);
    var metrics = (result.metrics || []).filter(Boolean);
    var sections: HTMLElement[] = [];
    var cellCount = 0;

    // Legend first: readers meet the dots ~30 times on the way down, so the
    // key has to come before the bays, not after them (UX review U4).
    sections.push(evidenceLegend());

    L.FAMILY_ORDER.forEach(function (family) {
      var fm = familyMetrics(metrics, family);
      if (!fm.length) return;
      // Jitter + shimmer fold into one cell when both are present.
      var byKey: Record<string, Metric> = {};
      fm.forEach(function (m) { byKey[m.key] = m; });
      var cells: HTMLElement[] = [];
      fm.forEach(function (m) {
        if (m.key === "shimmer_local" && byKey.jitter_local) return;
        if (m.key === "jitter_local" && byKey.shimmer_local) {
          cells.push(metricCell(
            L.mergedJitterShimmer(m, byKey.shimmer_local), false, result.targets, result.ranges,
            undefined, m.key
          ));
          return;
        }
        cells.push(metricCell(
          m, L.isLead(m), result.targets, result.ranges, result.band_edge_tolerances
        ));
      });
      cellCount += cells.length;
      sections.push(el("section", {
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

    var notes = L.unavailableNotes(metrics);
    if (notes.length) {
      sections.push(el("section", {
        class: "reveal rule pt-7 pb-6",
        attrs: { "data-block": "not_measured" },
        children: [
          el("p", { class: "kicker mb-3", text: "Not measured" }),
          el("ul", { class: "text-xs text-fog2", children: notes.map(function (n) {
            return el("li", { attrs: { "data-metric": n.key }, text: n.label + " — " + n.note });
          }) }),
        ],
      }));
    }

    // The three headline numbers above carry the report; every family's
    // readings sit behind one disclosure so they don't bury them.
    var disclosure = el("details", {
      class: "report-more rule",
      attrs: { id: "studio-all-metrics" },
      children: [
        el("summary", { class: "py-5 flex items-center gap-3", children: [
          el("span", { class: "kicker", text: "All metrics" }),
          el("span", { class: "mono text-xs text-fog2", text: String(cellCount) }),
        ] }),
      ].concat(sections),
    });
    disclosure.open = readViewState(ALL_METRICS_OPEN_KEY) === "1";
    disclosure.addEventListener("toggle", function () {
      writeViewState(ALL_METRICS_OPEN_KEY, disclosure.open ? "1" : "0");
    });
    host.appendChild(disclosure);
  }

  // ── public entry point ─────────────────────────────────────────────────────
  // Effective gender coding for this surface: the shared resolver
  // (per-surface override → global config) when it has an answer; the legacy
  // payload inference otherwise, so an unreachable /config degrades to the
  // pre-toggle behavior instead of guessing.
  function codingOnFor(metrics: Metric[]) {
      var resolved = G && G.effective ? G.effective("studio") : null;
    return resolved == null ? L.genderCodingOn(metrics) : resolved;
  }

  // The last UNSTRIPPED result + its rendered coding state, so the pill (and
  // a Settings change on another surface) can re-render this take with
  // classifications restored, not just removed.
  var lastResult: StudioReport | null = null;
  var lastCodingOn: boolean | null = null;
  var lastResonanceUnit: string | null = null;

  // Pin/flip this page's gender coding. The optimistic prefs write notifies
  // the subscription below, which re-renders (and reverts on failure).
  function toggleGenderCoding(currentlyOn: boolean) {
      if (!G) return;
    G.setSurface("studio", currentlyOn ? "off" : "on").catch(function (err) {
      console.warn("Studio gender-coding toggle failed; reverted.", err);
    });
  }

  {
    G.subscribe(function () {
      if (!lastResult) return;
      if (codingOnFor(lastResult.metrics || []) === lastCodingOn) return;
      renderStudio(lastResult);
    });
  }

  // A resonance-unit flip (Settings display pref) re-renders this take live so
  // the headline swaps between dispersion Hz and VTL cm without a reload. Guard
  // on the unit changing so the shared prefs notification (which also fires
  // for unrelated prefs and gender-coding flips) can't loop or double-render.
  {
    P.subscribe(function () {
      if (!lastResult) return;
      if (resonanceUnit() === lastResonanceUnit) return;
      renderStudio(lastResult);
    });
  }

  export function renderStudio(input: AnalysisReport) {
    let result = input as StudioReport;
    lastResult = result;
    lastCodingOn = codingOnFor(result.metrics || []);
    lastResonanceUnit = resonanceUnit();
    // Resolve BEFORE rendering and strip the classification annotations when
    // coding is off — every block below then renders through its existing
    // "no classification = coding off" path (verdict copy, spectrum fold,
    // pill state) without carrying a flag through each renderer.
    if (!lastCodingOn) {
      result = Object.assign({}, result, {
        metrics: L.stripClassifications(result.metrics || []),
      });
    }
    renderTop(result);
    renderBays(result);
    if (vowels) {
      try {
        vowels.render(result);
      } catch (e) {
        // Degrade to honestly-absent panels (never the previous take's
        // charts) and tell the user — silently-missing panels would read
        // as "this recording produced no vowel data".
        console.warn("vowel charts failed", e);
        try { vowels.clear(); } catch (_e) { /* already absent */ }
        onStatus?.("Vowel charts unavailable: " + (e instanceof Error ? e.message : String(e)), true);
      }
    }
    settleReveals(document.getElementById("studio-top"));
    settleReveals(document.getElementById("studio-bays"));
    settleReveals(document.getElementById("vowel-charts-grid"));
  }

  export function clearStudio() {
    lastResult = null;
    lastCodingOn = null;
    lastResonanceUnit = null;
    var top = document.getElementById("studio-top");
    if (top) { clear(top); top.classList.add("hidden"); }
    clear(document.getElementById("studio-bays"));
    if (vowels) vowels.clear();
  }

  // The user guide's page for each metric key (application.getDocsLinks).
  // Until it arrives the ⓘ explanations render without a Read more link; its
  // arrival re-renders the take on screen.
  var docsLinks: DocsLinks = {};
  function setDocsLinks(links: DocsLinks) {
    docsLinks = links;
    if (lastResult) renderStudio(lastResult);
  }

  export const studio = { render: renderStudio, clear: clearStudio, setStatusHandler, setDocsLinks };

let onStatus: ((message: string, error: boolean) => void) | undefined;
function setStatusHandler(handler: (message: string, error: boolean) => void) { onStatus = handler; }
