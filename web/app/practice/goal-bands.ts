/*
 * The bands a take scores against and the target line that names the pitch band: the take's
 * frozen pair while a take runs or its recap pends, the goal profile's otherwise, where the band
 * comes from, and the resonance display unit.
 */
import { application } from '../application/bootstrap';
import { bandReading } from '../band-status';
import * as L from '../practice-logic';
import { genderPrefs } from '../gender-prefs';
import { referenceRanges } from '../home/headline';
import { prefs as P } from '../prefs';
import { updateBands } from './live-gauges';
import { registry } from './registry';
import type { PracticeSurface } from './surface';
import type { PracticeState, PracticeUI } from './types';

// The scoring bands in effect right now: the take's frozen pair while a take
// is live or its recap pends, the live profile bands otherwise. state.take
// is cleared only when the take's story fully resolves (clearSessionPanel),
// so a recap still narrates the bands its samples were scored against.
export function takeBands(state: PracticeState): { target: L.Band | null; resonanceTarget: L.Band | null } {
  if (!state.take) return { target: state.target, resonanceTarget: state.resonanceTarget };
  const target = state.take.target;
  const exercise = state.takeDefinition;
  return {
    target: exercise?.metric === 'pitch_hz' ? L.exerciseBand(exercise) : target.goal_low_hz !== null && target.goal_high_hz !== null
      ? { low: target.goal_low_hz, high: target.goal_high_hz, direction: target.goal_direction ?? undefined } : null,
    resonanceTarget: exercise?.metric === 'formant_dispersion_hz' ? L.exerciseBand(exercise) : state.takeResonanceTarget,
  };
}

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
  const band = !t ? state.target : t.goal_low_hz !== null && t.goal_high_hz !== null ? { low: t.goal_low_hz, high: t.goal_high_hz } : null;
  return { band, loaded: !!state.take || state.targetLoaded, loadFailed: takeLoadFailed(state) };
}

// The target line's band (goalView), quiet until the first load resolves. The profile is named
// only while Practice's gender coding is on, and a saved Settings override reads as the custom
// band. Modules that name the goal band follow it through `onGoalBand`.
export function renderTargetAside(state: PracticeState, ui: PracticeUI) {
  if (!ui.targetLine) return;
  var prefs = P && P.get ? P.get() : null;
  ui.targetLine.render({
    ...goalView(state),
    custom: prefs?.target_overrides?.pitch?.low != null, profileKey: state.goalProfile,
    coding: genderPrefs.effective("practice") === true,
  });
  registry.call('onGoalBand', state);
}

// The reference ranges the pitch gauge draws as its ramp: only while Practice's gender coding is
// on (it follows the Gender coding setting unless Practice sets its own), and only once the
// reference profiles have loaded.
export function pitchRamp(state: PracticeState) {
  return genderPrefs.effective("practice") === true && state.pitchReferences?.length ? state.pitchReferences : null;
}

// The reference profiles' pitch ranges. A failed load draws no ramp, which is what coding off draws.
export function loadReferenceRanges(state: PracticeState) {
  return application.getProfiles().then(function (list) {
    state.pitchReferences = referenceRanges(list.profiles).pitch;
    updateBands(state);
  }).catch(function (err) {
    console.warn("Practice reference ranges failed to load; the gauge draws no ramp.", err);
  });
}

// The live pitch against the take's band by the shared band-status rule. A pitch
// exercise's tolerance widens the near reach, as it does for the take's scoring.
export function pitchReading(state: PracticeState, value: number | null) {
  var exercise = state.take ? state.takeDefinition : null;
  return bandReading("pitch", value, takeBands(state).target, "Hz", {
    marginSt: state.targets.near_margins.pitch, tolerance: exercise?.metric === "pitch_hz" ? exercise.tolerance : undefined,
  });
}

// ── resonance display unit (display.resonance_unit) ──────────────────────────
// The resonance gauge reads out formant dispersion in Hz by default (the
// canonical, source-of-truth metric) or VTL in cm (a derived DISPLAY unit,
// never a 0–100 score) when the user picks it in Settings. Only presentation
// changes — the gauge's axis stays in Hz. The spoken live-region readout
// (ringReadout) shares these so it can't drift from the visible numeral+unit.
export function resonanceUnit() {
  var prefs = P && P.get ? P.get() : null;
  return (prefs && prefs.display && prefs.display.resonance_unit) || "dispersion_hz";
}
// Re-apply the resonance unit to the gauges' units and band edges after a Settings flip. The
// live numeral picks up the new unit on the next packet.
export function applyResonanceUnit(state: PracticeState) {
  state.gauges.forEach(function (g) { g.updateBand(); });
}

export function loadTarget(surface: PracticeSurface) {
  const { state, ui } = surface;
  return application.getTargets().then(function (data) {
    state.targets = structuredClone(data);
    state.targetLoadFailed = false;
    state.targetLoaded = true;
    var t = data && data.targets && data.targets.pitch;
    if (t && t.low != null && t.high != null) {
      state.target = { low: t.low, high: t.high, direction: data.target_directions && data.target_directions.pitch };
    } else {
      // A tracking-only profile targets no pitch band: say so, the same way
      // resonance does, AND clear the band itself so no arc, verdict, tally,
      // or saved record can score against a band the user never set. (Also
      // the profile-switch path: a band loaded last visit must not survive a
      // switch to tracking-only.)
      state.target = null;
    }
    var rt = data && data.targets ? data.targets.resonance : null;
    state.resonanceTarget = rt && rt.low != null && rt.high != null
      ? { low: rt.low, high: rt.high }
      : null;
    // The aside and arcs render through the take-scoped view: mid-take
    // this refresh updates the PROFILE state above but the display keeps
    // narrating the frozen pair the samples are scored against.
    renderTargetAside(state, ui);
    updateBands(state);
    surface.targetSketch.render();
  }).catch(function (err) {
    // Every verdict on this surface — gauge pills, trace colour, the saved
    // record's % in the target band — is computed against these bands, so a failed
    // refresh must keep the last good bands (not silently null resonance)
    // and say so where the user can see it. The flag lets the recap tell
    // "your target couldn't load" apart from "you target no band" — with no
    // band at all there are NO defaults: the take simply runs unscored.
    state.targetLoadFailed = true;
    console.warn("Practice target load failed; keeping the current band.", err);
    renderTargetAside(state, ui);
    surface.setStatus(state.target
      ? "Couldn't refresh your target band — scoring against the last loaded band."
      : "Couldn't load your target band — this take won't score pitch against a band.");
  });
}
