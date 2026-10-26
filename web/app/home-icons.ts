import { svgEl } from './shared/dom-helpers';

// Small stroke icons for actions (prototype): built with createElementNS,
// never raw-HTML strings. currentColor follows the button's text colour.
var ICON_PATHS = {
  upload: "M12 16V4m0 0L7 9m5-5l5 5M5 20h14",
  mic: "M12 18.5A6.5 6.5 0 0018.5 12M12 18.5A6.5 6.5 0 015.5 12M12 18.5V22M9 22h6"
    + "M12 2.5a3 3 0 013 3v6a3 3 0 11-6 0v-6a3 3 0 013-3z",
  chevron: "M6 9l6 6 6-6",
  play: "M8 5l11 7-11 7V5z",
};
export function actionIcon(name: keyof typeof ICON_PATHS, size?: number) {
  var svg = svgEl("svg", {
    width: String(size || 16),
    height: String(size || 16),
    viewBox: "0 0 24 24",
    fill: "none",
    "aria-hidden": "true",
  });
  svg.appendChild(svgEl("path", {
    d: ICON_PATHS[name],
    stroke: "currentColor",
    "stroke-width": "1.7",
    "stroke-linecap": "round",
    "stroke-linejoin": "round",
  }));
  return svg;
}
