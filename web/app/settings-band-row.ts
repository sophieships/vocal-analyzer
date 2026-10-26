import * as L from './settings-logic';
import { el } from './shared/dom-helpers';
import { METRICS } from './settings-metrics';

/** What a band row's fields and reset link call back into Settings with. */
export interface BandRowActions {
  onEdit(metricKey: string, edge: "low" | "high", raw: string): void;
  onReset(metricKey: string): void;
}

/** One metric's editable band: low and high fields, the unit, and a reset link while it differs from the profile's band. */
export function bandRow(metric: typeof METRICS[number], band: L.Band, defaultBand: L.Band, actions: BandRowActions) {
  var lowInput = el("input", { class: "num", attrs: {
    value: fmt(band.low), inputmode: "decimal", "aria-label": metric.label + " low" },
    on: { change: function (e) { actions.onEdit(metric.key, "low", this.value); } } });
  var highInput = el("input", { class: "num", attrs: {
    value: fmt(band.high), inputmode: "decimal", "aria-label": metric.label + " high" },
    on: { change: function (e) { actions.onEdit(metric.key, "high", this.value); } } });

  var help = el("div", { class: "set-help", text: metric.help });
  var vtlHint = metric.vtl ? L.vtlBandHint(band) : null;
  if (vtlHint) help.appendChild(el("span", { class: "block mono text-fog2 mt-1", text: vtlHint }));

  var valid = L.validateBand(band.low, band.high);
  var narrow = L.narrowBandNote(metric.key, band.low, band.high);
  var unit = (L.DOMAINS[metric.key] && L.DOMAINS[metric.key].unit) || "Hz";
  var controls = [
    lowInput, el("span", { class: "to", text: "–" }), highInput,
    el("span", { class: "to", text: unit }),
  ];
  if (defaultBand && !L.bandsEqual(defaultBand, band)) {
    controls.push(el("a", { class: "reset-link ml-1", text: "reset",
      attrs: { href: "#settings", title: "Reset to profile default", role: "button" },
      on: { click: function (e) { e.preventDefault(); actions.onReset(metric.key); } } }));
  }

  return el("div", { class: "set-row", children: [
    el("div", { class: "min-w-0", children: [
      el("div", { class: "set-label", text: metric.label }),
      help,
      valid.ok ? null : el("div", { class: "text-xs mt-1", style: "color:var(--rust)", text: valid.error }),
      valid.ok && narrow ? el("div", { class: "set-help mt-1", text: narrow }) : null,
    ] }),
    el("div", { class: "flex items-center gap-2.5 shrink-0", children: controls }),
  ] });
}

// Hz bands are whole numbers; the ST band keeps one decimal (3.5 ST must
// not render — or clamp-report — as 4).
export function fmt(value: number) {
  if (!Number.isFinite(value)) return "";
  return String(Math.round(value * 10) / 10);
}
