import {el} from '../shared/dom-helpers';
import type {Metric, SpectrumRange} from './types';

// The anchored perception spectrum rows (pitch + dispersion) under the Studio verdict.
export function hasBands(range: SpectrumRange | undefined): range is SpectrumRange {
  return !!(range && range.masculine && range.androgynous && range.feminine);
}

export function spectrumRow(label: string, metric: Metric | null, range: SpectrumRange) {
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
      el("div", { class: "spec-labels text-[.6rem] text-fog2 mt-2", children: [
        el("span", { text: "masculine" }),
        el("span", { text: "androgynous" }),
        el("span", { text: "feminine" }),
      ] }),
    ],
  });
}
