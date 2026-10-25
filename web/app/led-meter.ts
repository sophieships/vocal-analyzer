// Home's LED-style meter: a row of segments lit up to the value, with the target band marked.
import * as M from './home-math';
import { el } from './shared/dom-helpers';

export function ledMeter(min: number, max: number, value: number | null | undefined, bandLo: number | null, bandHi: number | null, segs?: number) {
  segs = segs || 24;
  var meter = el("div", { class: "led mt-3" });
  var filled = Math.round(M.ledFraction(value, min, max) * segs);
  for (var i = 0; i < segs; i++) {
    var segVal = min + ((i + 0.5) / segs) * (max - min);
    var inBand = bandLo != null && bandHi != null && segVal >= bandLo && segVal <= bandHi;
    var seg = el("span", { class: "seg" + (inBand ? " band" : "") + (i < filled ? " on" : "") });
    seg.style.transitionDelay = i * 16 + "ms";
    meter.appendChild(seg);
  }
  requestAnimationFrame(function () {
    requestAnimationFrame(function () {
      meter.classList.add("go");
    });
  });
  return meter;
}
