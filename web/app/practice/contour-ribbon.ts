/*
 * The contour ribbon inside the live gauge (PRACTICE.md, "Contour exercises"): a moving pitch
 * contour's prescribed path, widened by the exercise tolerance, across the gauge's time axis.
 * "Now" sits at the gauge's now position; the five seconds behind it hold the trace and the
 * space ahead shows the next three seconds of the path at the same rate. The exercise loops, as
 * its scores do (timestamp modulo duration).
 */
import * as L from '../practice-logic';
import type { Domain } from '../components/band-domain';
import type { Exercise } from './types';

/** Seconds of trace behind "now" while a contour shows. */
export const CONTOUR_PAST_S = 5;
const STEP_S = 0.1;

/** The prescribed value at exercise time `t` (looped), by straight lines between the points. */
function targetAt(exercise: Exercise, t: number): number | null {
  const points = exercise.targets ?? [];
  if (!points.length || !(exercise.duration_s > 0) || t < 0) return null;
  const at = t % exercise.duration_s;
  const times = points.map((point) => point.time_s ?? 0);
  if (at <= times[0]) return points[0].value;
  for (let i = 1; i < points.length; i++) {
    if (at <= times[i]) {
      const span = times[i] - times[i - 1];
      return span > 0
        ? points[i - 1].value +
            ((points[i].value - points[i - 1].value) * (at - times[i - 1])) / span
        : points[i].value;
    }
  }
  return points[points.length - 1].value;
}

/** The ribbon's area and center line as SVG paths in the plot's 0–100 box, with "now" at `nowX` and exercise time `nowS`. */
export function ribbonPaths(exercise: Exercise, nowS: number, domain: Domain, nowX: number) {
  const perS = nowX / CONTOUR_PAST_S;
  const y = (value: number) =>
    (100 - L.pitchFraction(value, domain.min, domain.max) * 100).toFixed(1);
  const upper: string[] = [],
    lower: string[] = [],
    center: string[] = [];
  const steps = Math.floor((CONTOUR_PAST_S + (100 - nowX) / perS) / STEP_S + 1e-9);
  for (let i = 0; i <= steps; i++) {
    const s = i * STEP_S - CONTOUR_PAST_S;
    const value = targetAt(exercise, nowS + s);
    if (value === null) continue;
    const x = (nowX + s * perS).toFixed(1);
    const edge = L.toleranceRange(exercise, value);
    upper.push(x + ' ' + y(edge.high));
    lower.unshift(x + ' ' + y(edge.low));
    center.push(x + ' ' + y(value));
  }
  if (!center.length) return { area: '', center: '' };
  return { area: 'M ' + upper.concat(lower).join(' L ') + ' Z', center: 'M ' + center.join(' L ') };
}
