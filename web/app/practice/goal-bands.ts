/*
 * The bands a take scores against and the aside that names them: the take's frozen pair while a
 * take runs or its recap pends, the goal profile's otherwise, where each band comes from, and the
 * resonance display unit.
 */
import { application } from '../application/bootstrap';
import { bandReading } from '../band-status';
import * as L from '../practice-logic';
import { prefs as P } from '../prefs';
import { updateBands } from './live-gauges';
import { resBandText } from './resonance-unit';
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

// The aside's goal band and resonance band: a take's frozen pair while it is live or its recap
// pends, the profile's otherwise; quiet until the first load resolves.
export function renderTargetAside(state: PracticeState, ui: PracticeUI) {
  if (!ui.targetText) return;
  if (!state.take && !state.targetLoaded && !state.targetLoadFailed) return;
  var bands = takeBands(state), t = state.take?.target;
  var goal = !t ? bands.target : t.goal_low_hz !== null && t.goal_high_hz !== null ? { low: t.goal_low_hz, high: t.goal_high_hz } : null;
  ui.targetText.textContent = goal
    ? Math.round(goal.low) + "–" + Math.round(goal.high) + " Hz"
    : takeLoadFailed(state) ? "Couldn't load" : "Not targeted";
  ui.resTargetText.textContent = bands.resonanceTarget
    ? resBandText(bands.resonanceTarget, state.resonanceUnit)
    : "Not targeted";
  updateResUnitLabels(state, ui);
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
// The aside's resonance-target section label names the unit on show.
export function updateResUnitLabels(state: PracticeState, ui: PracticeUI) {
  if (!ui.resTargetLabel) return;
  ui.resTargetLabel.textContent = state.resonanceUnit === "vtl_cm"
    ? "Resonance target · vocal tract length"
    : "Resonance target · formant dispersion";
}
// Re-apply the resonance unit to the already-built DOM after a Settings flip:
// the gauges' units and band edges, the aside target line and its section label.
// The live numeral picks up the new unit on the next packet (idle gauges read
// "—"), so nothing here touches it.
export function applyResonanceUnit(state: PracticeState, ui: PracticeUI) {
  state.gauges.forEach(function (g) { g.updateBand(); });
  updateResUnitLabels(state, ui);
  if (ui.resTargetText) {
    ui.resTargetText.textContent = state.resonanceTarget
      ? resBandText(state.resonanceTarget, state.resonanceUnit) : "Not targeted";
  }
}

// Where each band actually comes from: a saved Settings override ("your
// custom band") or the goal profile's reference band, named. Honest
// provenance — the bands here never derive from a single reading.
var PROFILE_LABELS: Record<string, string> = {
  feminine_reference: "feminine reference",
  masculine_reference: "masculine reference",
  androgynous_reference: "androgynous reference",
  custom_tracking_only: "tracking-only",
};

function provenanceText(overridden: boolean, profileKey?: string) {
  if (overridden) return "your custom band";
  var label = profileKey ? PROFILE_LABELS[profileKey] : undefined;
  return label ? "from your " + label + " profile" : "from your goal profile";
}

export function updateProvenance(state: PracticeState, ui: PracticeUI) {
  if (!ui.pitchProvenance) return;
  var prefs = P && P.get ? P.get() : null;
  var overrides = (prefs && prefs.target_overrides) || {};
  ui.pitchProvenance.textContent = provenanceText(overrides.pitch?.low != null, state.goalProfile);
  ui.resProvenance.textContent = provenanceText(!!overrides.resonance, state.goalProfile);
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
