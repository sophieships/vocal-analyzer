// Glyphs for Practice's controls, built with createElementNS.
import { svgEl } from '../shared/dom-helpers';

// Lower-case "i" in a circle for the gauge info affordance — createElementNS
// only (no innerHTML). currentColor so the button's :hover state tints it.
export function infoIcon() {
  var svg = svgEl("svg", { width: "15", height: "15", viewBox: "0 0 24 24", fill: "none", "aria-hidden": "true" });
  svg.appendChild(svgEl("circle", { cx: "12", cy: "12", r: "9", stroke: "currentColor", "stroke-width": "1.6" }));
  svg.appendChild(svgEl("line", { x1: "12", y1: "11", x2: "12", y2: "16.5", stroke: "currentColor", "stroke-width": "1.6", "stroke-linecap": "round" }));
  svg.appendChild(svgEl("circle", { cx: "12", cy: "7.75", r: "1.05", fill: "currentColor" }));
  return svg;
}

// Square glyph for the transport button while it reads Stop.
export function stopIcon() {
  var svg = svgEl("svg", { width: "14", height: "14", viewBox: "0 0 24 24", "aria-hidden": "true" });
  svg.appendChild(svgEl("rect", { x: "6", y: "6", width: "12", height: "12", rx: "2", fill: "currentColor" }));
  return svg;
}
