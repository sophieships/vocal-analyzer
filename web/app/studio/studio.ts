import * as L from './studio-logic';
import {el} from '../shared/dom-helpers';
import {prefs as P, resonanceUnit} from '../prefs';
import {genderPrefs as G} from '../gender-prefs';
import * as vowels from './vowel-charts';
import type {AnalysisReport, DocsLinks} from '../application/generated';
import type {Metric, Targets, Ranges, StudioReport, Tolerances, NearMargins} from './types';
import {button} from '../components/button';
import {clearReading, metricExplain, renderReading, setReadingHandlers, type Recording, type ReadingHandlers} from './reading';
/*
 * Studio results renderer. From one analysis result it renders the reading's top into
 * #studio-top (reading.ts: headline, hero band-scales, reference ranges) and, into #studio-bays,
 * the "Everything measured" card whose family buttons open that family's metric cells, the
 * vowel charts (vowel-charts.ts) or the metrics this recording could not give.
 *
 * Resonance is led by formant dispersion in Hz (canonical default), VTL is
 * "derived from dispersion", and F1/F2/F3 are detail — matching the metric
 * policy (§4). DOM is built with createElement/textContent (security hook).
 * The branchy pure logic lives in studio-logic.ts so it is unit-testable without a DOM.
 */


  // ── DOM helpers ───────────────────────────────────────────────────────────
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

  // ── family patch-bays ──────────────────────────────────────────────────────
  var CATEGORY_RANK: Record<string, number> = { primary: 0, coherence: 1, secondary: 2, detail: 3, warning: 9 };

  function metricCell(
    metric: Metric, lead: boolean, targets?: Targets, ranges?: Ranges, tolerances?: Tolerances,
    margins?: NearMargins,
    docsKey: string = metric.key
  ) {
    // Status caption: target-band deltas / descriptive context from the
    // pure logic. The renderer-side notes below cover vtl_cm and legacy
    // PVQD payloads; compactCell's caption wins whenever structured extras
    // exist (the normal case for PVQD).
    var note = null;
    var tone = null;
    var status = L.cellStatus(metric, targets, tolerances, margins);
    if (status) {
      note = status.caption;
      tone = status.tone || null;
    }
    if (metric.key === "vtl_cm") note = "derived from dispersion";
    else if (metric.key === "voice_quality_perception") {
      // Defuse the bare severity number (UX review U3): polarity + boundary.
      note = "predicted listener rating · 0 = typical — not a gender score";
    }

    // A metric with an explanation gets the Explain control (reading.ts metricExplain).
    var explain = metricExplain(metric, docsLinks, docsKey);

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

    // The label keeps its longest word whole: where the dot and Explain do not fit beside it, they
    // wrap under it.
    var children = [
      el("div", { class: "flex flex-wrap items-center gap-1.5", children: [
        el("span", {
          class: "text-[.6rem] uppercase tracking-wide text-fog2 font-600 break-words",
          text: L.shortLabelOf(metric),
          title: metric.tooltip || metric.label,
        }),
        evidenceDot(metric),
        explain,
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
    var items = L.evidenceLegend().map(function (entry) {
      return el("span", { class: "inline-flex items-center gap-1.5 text-[.62rem] text-fog2", children: [
        el("span", { class: "ev " + entry.cls }), document.createTextNode(entry.label),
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

  // The families "Everything measured" has opened for the recording on screen; a re-render keeps them.
  var openFamilies: Record<string, boolean> = {};

  function familySection(family: string, children: HTMLElement[]) {
    return el("section", {
      class: "reveal rule pt-7 pb-6 va-family",
      attrs: { "data-family": family, "aria-label": family },
      children: children,
    });
  }

  // Shows or hides one family's detail (each .va-family carrying data-family).
  function setFamilyOpen(family: string, open: boolean) {
    openFamilies[family] = open;
    document.querySelectorAll<HTMLElement>('.va-family[data-family="' + family + '"]').forEach(function (node) {
      node.toggleAttribute("data-open", open);
    });
  }

  // The card: its sentence, Show everything, and one button per family with its count. A family
  // button opens that family's detail below and moves to it; pressed again, it closes it.
  function everythingMeasured(counts: Array<{ family: string; count: number }>, sentence: string) {
    var familyButtons = counts.map(function (entry) {
      var node = button({ label: entry.family + " " + entry.count, kind: "secondary", dense: true, onPress: function () {
        var open = !openFamilies[entry.family];
        setFamilyOpen(entry.family, open);
        node.setAttribute("aria-expanded", String(open));
        syncAll();
        if (open) document.querySelector('.va-family[data-family="' + entry.family + '"]')?.scrollIntoView({ block: "start" });
      } });
      node.setAttribute("aria-expanded", String(!!openFamilies[entry.family]));
      return node;
    });
    var all = button({ label: "Show everything", kind: "secondary", onPress: function () {
      var open = !counts.every(function (entry) { return openFamilies[entry.family]; });
      counts.forEach(function (entry, i) {
        setFamilyOpen(entry.family, open);
        familyButtons[i].setAttribute("aria-expanded", String(open));
      });
      syncAll();
    } });
    function syncAll() {
      all.setAttribute("aria-expanded", String(counts.every(function (entry) { return openFamilies[entry.family]; })));
    }
    syncAll();
    return el("section", {
      class: "va-measured",
      attrs: { "data-block": "everything_measured", "aria-labelledby": "studio-measured-title" },
      children: [
        el("div", { class: "va-measured__head", children: [
          el("div", { children: [
            el("h2", { class: "va-measured__title", attrs: { id: "studio-measured-title" }, text: "Everything measured" }),
            el("p", { class: "va-caption", text: sentence }),
          ] }),
          all,
        ] }),
        el("div", { class: "va-measured__families", children: familyButtons }),
      ],
    });
  }

  function renderBays(result: StudioReport, vowelCharts: number) {
    const host = document.getElementById("studio-bays");
    if (!host) return;
    clear(host);
    var metrics = (result.metrics || []).filter(Boolean);
    var sections: HTMLElement[] = [];
    var counts: Array<{ family: string; count: number }> = [];
    var cellCount = 0;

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
            undefined, undefined, m.key
          ));
          return;
        }
        cells.push(metricCell(
          m, L.isLead(m), result.targets, result.ranges, result.band_edge_tolerances,
          result.near_margins
        ));
      });
      cellCount += cells.length;
      counts.push({ family: family, count: cells.length });
      sections.push(familySection(family, [
        el("h3", { class: "kicker mb-5", text: family }),
        el("div", { class: "bay-wrap", attrs: { "data-block": "patch_bay" }, children: [
          el("div", { class: "bay grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5", children: cells }),
        ] }),
      ]));
    });
    var families = counts.length;
    if (vowelCharts) counts.push({ family: "Vowels", count: vowelCharts });

    var notes = L.unavailableNotes(metrics);
    if (notes.length) {
      counts.push({ family: "Not measured", count: notes.length });
      sections.push(familySection("Not measured", [
        el("h3", { class: "kicker mb-3", text: "Not measured" }),
        el("ul", { class: "text-xs text-fog2", attrs: { "data-block": "not_measured" }, children: notes.map(function (n) {
          return el("li", { attrs: { "data-metric": n.key }, text: n.label + " — " + n.note });
        }) }),
      ]));
    }
    // The evidence dots' key leads the cells it explains (UX review U4); it shows with any family.
    if (sections.length) sections.unshift(evidenceLegend());

    host.appendChild(everythingMeasured(counts, L.measuredSummary({
      measurements: cellCount, families: families, vowelCharts: vowelCharts, unmeasured: notes.length,
    })));
    sections.forEach(function (section) { host.appendChild(section); });
    counts.forEach(function (entry) { setFamilyOpen(entry.family, !!openFamilies[entry.family]); });
  }

  // ── public entry point ─────────────────────────────────────────────────────
  // Effective gender coding for this surface: the shared resolver
  // (per-surface override → global config) when it has an answer; the legacy
  // payload inference otherwise, so an unreachable /config degrades to the
  // pre-toggle behavior instead of guessing.
  function codingOnFor(metrics: Metric[]) {
    var resolved = G.effective("studio");
    return resolved == null ? L.genderCodingOn(metrics) : resolved;
  }

  // The last result and the coding state and unit it was rendered with, so the Reference ranges
  // switch, a Settings change on another surface or the arrival of the guide's links re-render it.
  var lastResult: StudioReport | null = null;
  var lastCodingOn: boolean | null = null;
  var lastResonanceUnit: string | null = null;
  // The open recording's name and date, from the session the reading was loaded from.
  var recording: Recording | null = null;

  G.subscribe(function () {
    if (!lastResult) return;
    if (codingOnFor(lastResult.metrics || []) === lastCodingOn) return;
    renderStudio(lastResult);
  });

  // A resonance-unit flip (Settings display pref) re-renders this take live so
  // the hero scale swaps between dispersion Hz and VTL cm without a reload. Guard
  // on the unit changing so the shared prefs notification (which also fires
  // for unrelated prefs and gender-coding flips) can't loop or double-render.
  P.subscribe(function () {
    if (!lastResult) return;
    if (resonanceUnit() === lastResonanceUnit) return;
    renderStudio(lastResult);
  });

  // The vowel charts shown, rendered first so the card can count them. A failure leaves the
  // panels absent (never the previous take's charts) and says so, so missing panels never read
  // as "this recording produced no vowel data".
  function renderVowels(result: StudioReport) {
    try {
      vowels.render(result as AnalysisReport);
    } catch (e) {
      console.warn("vowel charts failed", e);
      vowels.clear();
      onStatus?.("Couldn't draw the vowel charts", e instanceof Error ? e.message : String(e));
    }
    return ["vowel-space-panel", "vowel-bars-panel"].filter(function (id) {
      var panel = document.getElementById(id);
      return !!panel && !panel.hidden;
    }).length;
  }

  export function renderStudio(input: AnalysisReport) {
    const result = input as StudioReport;
    lastResult = result;
    lastCodingOn = codingOnFor(result.metrics || []);
    lastResonanceUnit = resonanceUnit();
    const top = document.getElementById("studio-top");
    if (top) {
      renderReading(top, {
        result: result, recording: recording, codingOn: lastCodingOn,
        resonanceUnit: lastResonanceUnit, docsLinks: docsLinks,
      });
    }
    renderBays(result, renderVowels(result));
    settleReveals(document.getElementById("studio-bays"));
    settleReveals(document.getElementById("vowel-charts-grid"));
  }

  export function clearStudio() {
    lastResult = null;
    lastCodingOn = null;
    lastResonanceUnit = null;
    recording = null;
    openFamilies = {};
    clearReading(document.getElementById("studio-top"));
    clear(document.getElementById("studio-bays"));
    vowels.clear();
  }

  // The user guide's page for each metric key (application.getDocsLinks).
  // Until it arrives the explanations render without a Read more link; its
  // arrival re-renders the take on screen.
  var docsLinks: DocsLinks = {};
  function setDocsLinks(links: DocsLinks) {
    docsLinks = links;
    if (lastResult) renderStudio(lastResult);
  }

  /** Names the recording the next render reads; clearStudio forgets it. */
  function setRecording(next: Recording | null) { recording = next; }

  let onStatus: ((title: string, caption: string) => void) | undefined;
  function setHandlers(next: ReadingHandlers & { status(title: string, caption: string): void }) {
    onStatus = next.status;
    setReadingHandlers(next);
  }

  export const studio = { render: renderStudio, clear: clearStudio, setHandlers, setDocsLinks, setRecording };
