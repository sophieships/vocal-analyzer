// Gauge and feedback cases for practice_flow.mjs: the Metric chip's gauge choice and what it
// persists, the feedback mode, the live readouts in each resonance unit, and the target line.
// practice_flow.mjs runs them with its own cases; tests/test_web/test_practice_gauges_js.py,
// test_practice_flow_js.py and test_practice_targets_js.py assert on them.

import { defaultBootBodies } from "./boot-fetch.mjs";
import {
  boot, deferred, drain, gauges, guidedBodies, lastRecord, mergePrefs, recapNumbers, silent, text, voiced,
} from "./practice_flow_fixture.mjs";

export const GAUGE_CASES = {
  async gauge_picker_persists_the_choice() {
    const ctx = await boot();
    const initial = gauges(ctx).map((g) => g.title);
    const initialChip = ctx.ui.metricChip.root.querySelector("button").getAttribute("aria-label");
    const targetLineShown = () => !ctx.ui.targetLine.root.hidden;
    const initialTargetLine = targetLineShown();
    await ctx.chooseMetric("Resonance");
    const resonance = {
      gauges: gauges(ctx).map((g) => g.title),
      chip: ctx.ui.metricChip.root.querySelector("button").getAttribute("aria-label"),
      sheetOpen: ctx.window.document.querySelector(".va-sheet") !== null,
      targetLine: targetLineShown(),
    };
    await ctx.chooseMetric("Both");
    return {
      initial, initialChip, initialTargetLine, resonance,
      bothSplit: ctx.ui.gaugesRow.hasAttribute("data-both"),
      both: gauges(ctx).map((g) => g.title),
      bothTargetLine: targetLineShown(),
      patches: ctx.callsOf("patchPreferences").map((args) => args[0]),
    };
  },

  async gauge_click_before_preferences_load() {
    // Neither the preferences GET nor the PATCH has answered when the
    // click lands. The GET was sent before the click, so it answers with the
    // stored preferences from before the PATCH.
    const patched = deferred();
    const ctx = await boot({
      pendingPreferences: true,
      ops: { patchPreferences: () => patched.promise },
    });
    await ctx.chooseMetric("Resonance");
    const beforeLoad = gauges(ctx).map((g) => g.title);
    const patches = ctx.callsOf("patchPreferences").map((args) => args[0]);
    patched.resolve(JSON.parse(JSON.stringify(mergePrefs(ctx.bodies.preferences, patches[0]))));
    await drain();
    ctx.resolvePreferences();
    await drain();
    return { beforeLoad, patches, afterLoad: gauges(ctx).map((g) => g.title) };
  },

  async feedback_mode_persists_per_field() {
    const ctx = await boot();
    const control = text(ctx.ui.feedbackControl);
    const label = text(ctx.ui.feedbackControl.previousElementSibling);
    await ctx.click(ctx.ui.feedbackButtons.blind);
    return {
      control, label,
      dataFb: ctx.ui.main.getAttribute("data-fb"),
      pressed: ctx.ui.feedbackButtons.blind.getAttribute("aria-pressed"),
      patches: ctx.callsOf("patchPreferences").map((args) => args[0]),
    };
  },

  async manual_carryover_pick_practices_blind() {
    const ctx = await boot({ bodies: guidedBodies() });
    await ctx.pick("carryover-prompt");
    const picked = {
      dataFb: ctx.ui.main.getAttribute("data-fb"),
      blindPressed: ctx.ui.feedbackButtons.blind.getAttribute("aria-pressed"),
    };
    await ctx.takeToRecap();
    await ctx.click(ctx.ui.saveBtn);
    const record = lastRecord(ctx);
    return {
      picked,
      record: { feedback_mode: record.feedback_mode, stage_kind: record.stage_kind,
        plan_id: record.plan_id },
    };
  },

  async resonance_readouts() {
    const bodies = {
      preferences: {
        ...defaultBootBodies().preferences,
        layout: { practice: [{ id: "ring", type: "ring", fields: ["f0", "formant_dispersion"] }] },
      },
    };
    const ctx = await boot({ bodies });
    const idle = gauges(ctx);
    await ctx.startTake();
    await ctx.sing([200, 200, 200, 200, 200, 200, 200],
      { resonance: { formant_dispersion_hz: 1234 } });
    // The pill names a state once it has held 150 ms.
    ctx.clock.now += 200;
    await ctx.sing([200], { resonance: { formant_dispersion_hz: 1234 } });
    const liveHz = gauges(ctx);
    // What the page shows, leaving out the spoken live regions.
    const shownText = (node) => node.nodeType === 3 ? node.textContent
      : node.classList?.contains("sr-only") ? "" : [...node.childNodes].map(shownText).join("");
    const pageText = shownText(ctx.window.document.body);
    await ctx.M.prefs.patch({ display: { resonance_unit: "vtl_cm" } });
    await drain();
    ctx.clock.now += 5_000; // past the spoken readout's minimum gap
    ctx.client.cb.onPacket(voiced(200, { resonance: { formant_dispersion_hz: 1234 } }));
    await drain();
    return {
      idle, liveHz, liveCm: gauges(ctx),
      noBandMentions: pageText.split("rougher estimate").length - 1,
    };
  },

  // The server keeps sending a resonance value for a few hundred ms after the voice stops (its
  // trailing window still holds voiced frames). Silent packets carrying 1600 Hz, and the onset
  // frame the voicing gate refuses, must leave the 1000 Hz readout, trace and recap untouched.
  async silent_frames_add_nothing_to_resonance() {
    const bodies = {
      preferences: {
        ...defaultBootBodies().preferences,
        layout: { practice: [{ id: "ring", type: "ring", fields: ["formant_dispersion"] }] },
      },
    };
    const ctx = await boot({ bodies });
    await ctx.startTake();
    const tone = { resonance: { formant_dispersion_hz: 1000 } };
    const stray = { resonance: { formant_dispersion_hz: 1600 } };
    await ctx.sing([200, 200, 200, 200, 200, 200], tone);
    const voicedTrace = [...ctx.state.resonanceTrace];
    for (let i = 0; i < 10; i++) {
      ctx.client.cb.onPacket({ ...silent(), ...stray });
    }
    ctx.client.cb.onPacket(voiced(200, stray)); // the onset frame after silence
    await drain();
    const afterSilence = ctx.state.resonanceTrace.slice(voicedTrace.length);
    const afterSilenceGauge = gauges(ctx)[0].numeral;
    ctx.client.cb.onPacket(voiced(200, tone));
    await drain();
    const resumed = ctx.state.resonanceTrace.at(-1);
    ctx.clock.now += 20_000;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped("job-1");
    await drain();
    await ctx.click(ctx.ui.skipRatingBtn);
    return { voicedTrace, afterSilence, afterSilenceGauge, resumed, recap: recapNumbers(ctx.ui) };
  },

  // The target line names the goal profile only while Practice's gender coding is on; a custom
  // band says so in either state.
  async target_line_follows_coding_and_overrides() {
    const ctx = await boot();
    const line = () => ({ label: text(ctx.ui.targetLine.root.querySelector(".va-target-line__label")),
      value: text(ctx.ui.targetLine.value), source: text(ctx.ui.targetLine.source) });
    const codingOn = line();
    const editLinks = Array.from(ctx.ui.targetLine.root.querySelectorAll("a")).map((a) =>
      [a.textContent, a.getAttribute("href")]);
    await ctx.M.prefs.patch({ surface_display: { practice: { gender_coding: "off" } } });
    await drain();
    const codingOff = line();
    await ctx.M.prefs.patch({ target_overrides: { pitch: { low: 170, high: 240 } } });
    await drain();
    const customOff = line();
    await ctx.M.prefs.patch({ surface_display: { practice: { gender_coding: "on" } } });
    await drain();
    return { codingOn, codingOff, customOff, customOn: line(), editLinks };
  },
};
