/*
 * The bands a take scores against and the band line that names the pitch band: the take's
 * frozen pair while a take runs or its recap pends, the goal profile's otherwise, where the band
 * comes from, and the resonance display unit.
 */
import { application } from '../application/bootstrap';
import { bandReading } from '../band-status';
import type { RangeName } from '../components/status-pill';
import * as L from '../practice-logic';
import { prefs as P } from '../prefs';
import { updateBands } from './live-gauges';
import { registry } from './registry';
import type { PracticeSurface } from './surface';
import type { Exercise, PracticeState, PracticeUI } from './types';

// The scoring bands in effect right now: the take's frozen pair while a take
// is live or its recap pends, the live profile bands otherwise. state.take
// is cleared only when the take's story fully resolves (clearSessionPanel),
// so a recap still narrates the bands its samples were scored against.
export function takeBands(state: PracticeState): {
  target: L.Band | null;
  resonanceTarget: L.Band | null;
} {
  if (!state.take) return { target: state.target, resonanceTarget: state.resonanceTarget };
  const target = state.take.target;
  const exercise = state.takeDefinition;
  return {
    target:
      exercise?.metric === 'pitch_hz'
        ? L.exerciseBand(exercise)
        : target.goal_low_hz !== null && target.goal_high_hz !== null
          ? {
              low: target.goal_low_hz,
              high: target.goal_high_hz,
              direction: target.goal_direction ?? undefined,
            }
          : null,
    resonanceTarget:
      exercise?.metric === 'formant_dispersion_hz'
        ? L.exerciseBand(exercise)
        : state.takeResonanceTarget,
  };
}

/** What takeBands' pitch range is called: a pitch exercise's own target, the learner's band otherwise. */
export const pitchRangeName = (exercise: Exercise | null | undefined): RangeName =>
  exercise?.metric === 'pitch_hz' ? 'the target' : 'your band';

// The load-failure provenance for the same scope: while a take is live or
// deciding, the recap must narrate the take's OWN story ("your target
// couldn't load" vs "you target no band"), not whatever the latest refresh
// did after the samples were already scored.
export function takeLoadFailed(state: PracticeState) {
  return state.take ? state.takeTargetLoadFailed : state.targetLoadFailed;
}

/** The goal band: a take's frozen one while it is live or its recap pends, the profile's otherwise. */
export function goalView(state: PracticeState) {
  const t = state.take?.target;
  const band = !t
    ? state.target
    : t.goal_low_hz !== null && t.goal_high_hz !== null
      ? { low: t.goal_low_hz, high: t.goal_high_hz }
      : null;
  return { band, loaded: !!state.take || state.targetLoaded, loadFailed: takeLoadFailed(state) };
}

// The pitch gauge's band line (goalView), quiet until the first load resolves. A saved Settings
// override reads as the custom band. rebuildGauges calls it for a new gauge.
export function renderBandLine(state: PracticeState) {
  const prefs = P && P.get ? P.get() : null;
  const view = { ...goalView(state), custom: prefs?.target_overrides?.pitch?.low != null };
  state.gauges.forEach((g) => g.bandLine?.render(view));
}

// The goal band changed: the band line and the modules that name it (`onGoalBand`) follow, once
// the page is built.
export function renderGoalBand(state: PracticeState, ui: PracticeUI) {
  if (!ui.gaugesRow) return;
  renderBandLine(state);
  registry.call('onGoalBand', state);
}

// The live pitch against the take's band by the shared band-status rule. A pitch
// exercise's tolerance widens the near reach, as it does for the take's scoring.
export function pitchReading(state: PracticeState, value: number | null) {
  const exercise = state.take ? state.takeDefinition : null;
  return bandReading('pitch', value, takeBands(state).target, 'Hz', {
    marginSt: state.targets.near_margins.pitch,
    tolerance: exercise?.metric === 'pitch_hz' ? exercise.tolerance : undefined,
    range: pitchRangeName(exercise),
  });
}

// ── resonance display unit (display.resonance_unit) ──────────────────────────
// The resonance gauge reads out formant dispersion in Hz by default (the
// canonical, source-of-truth metric) or VTL in cm (a derived DISPLAY unit,
// never a 0–100 score) when the user picks it in Settings. Only presentation
// changes — the gauge's axis stays in Hz.
export function resonanceUnit() {
  const prefs = P && P.get ? P.get() : null;
  return (prefs && prefs.display && prefs.display.resonance_unit) || 'dispersion_hz';
}
// Re-apply the resonance unit to the gauges' units and band edges after a Settings flip. The
// live numeral picks up the new unit on the next packet.
export function applyResonanceUnit(state: PracticeState) {
  state.gauges.forEach(function (g) {
    g.updateBand();
  });
}

export function loadTarget(surface: PracticeSurface) {
  const { state, ui } = surface;
  return application
    .getTargets()
    .then(function (data) {
      state.targets = structuredClone(data);
      state.targetLoadFailed = false;
      state.targetLoaded = true;
      const t = data && data.targets && data.targets.pitch;
      if (t && t.low != null && t.high != null) {
        state.target = {
          low: t.low,
          high: t.high,
          direction: data.target_directions && data.target_directions.pitch,
        };
      } else {
        // A tracking-only profile targets no pitch band: say so, the same way
        // resonance does, AND clear the band itself so no arc, verdict, tally,
        // or saved record can score against a band the user never set. (Also
        // the profile-switch path: a band loaded last visit must not survive a
        // switch to tracking-only.)
        state.target = null;
      }
      const rt = data && data.targets ? data.targets.resonance : null;
      state.resonanceTarget =
        rt && rt.low != null && rt.high != null ? { low: rt.low, high: rt.high } : null;
      // The band line and arcs render through the take-scoped view: mid-take
      // this refresh updates the PROFILE state above but the display keeps
      // narrating the frozen pair the samples are scored against.
      renderGoalBand(state, ui);
      updateBands(state);
    })
    .catch(function (err) {
      // Every verdict on this surface — gauge pills, trace color, the saved
      // record's % in the target band — is computed against these bands, so a failed
      // refresh must keep the last good bands (not silently null resonance)
      // and say so where the user can see it. The flag lets the recap tell
      // "your target couldn't load" apart from "you target no band" — with no
      // band at all there are NO defaults: the take simply runs unscored.
      state.targetLoadFailed = true;
      console.warn('Practice target load failed; keeping the current band.', err);
      renderGoalBand(state, ui);
      surface.setStatus(
        state.target
          ? "Couldn't refresh your band. This take is scored against the last one loaded."
          : "Couldn't load your band, so this take's pitch isn't scored against one."
      );
    });
}
