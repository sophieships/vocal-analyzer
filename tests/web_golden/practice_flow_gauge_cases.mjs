// Gauge and feedback cases for practice_flow.mjs: Take settings' Show choice and what it
// persists, the feedback mode, the live readouts in each resonance unit, and the band line.
// practice_flow.mjs runs them with its own cases; tests/test_web/test_practice_gauges_js.py,
// test_practice_flow_js.py and test_practice_targets_js.py assert on them.

import { defaultBootBodies } from './boot-fetch.mjs';
import { openTakeSettings } from './practice-take-settings.mjs';
import {
  bandLine,
  boot,
  deferred,
  drain,
  gauges,
  guidedBodies,
  lastRecord,
  mergePrefs,
  silent,
  text,
  voiced,
} from './practice_flow_fixture.mjs';

export const GAUGE_CASES = {
  async gauge_picker_persists_the_choice() {
    const ctx = await boot();
    const initial = gauges(ctx).map((g) => g.title);
    const pressed = () =>
      [...ctx.ui.gaugeChoice.querySelectorAll('button')]
        .filter((button) => button.getAttribute('aria-pressed') === 'true')
        .map(text);
    const initialChip = pressed();
    const targetLineShown = () => bandLine(ctx.ui, 'value') !== null;
    const initialTargetLine = targetLineShown();
    await ctx.chooseMetric('Resonance');
    const resonance = {
      gauges: gauges(ctx).map((g) => g.title),
      chip: pressed(),
      targetLine: targetLineShown(),
    };
    await ctx.chooseMetric('Both');
    return {
      initial,
      initialChip,
      initialTargetLine,
      resonance,
      bothSplit: ctx.ui.gaugesRow.hasAttribute('data-both'),
      both: gauges(ctx).map((g) => g.title),
      bothTargetLine: targetLineShown(),
      patches: ctx.callsOf('patchPreferences').map((args) => args[0]),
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
    await ctx.chooseMetric('Resonance');
    const beforeLoad = gauges(ctx).map((g) => g.title);
    const patches = ctx.callsOf('patchPreferences').map((args) => args[0]);
    patched.resolve(JSON.parse(JSON.stringify(mergePrefs(ctx.bodies.preferences, patches[0]))));
    await drain();
    ctx.resolvePreferences();
    await drain();
    return { beforeLoad, patches, afterLoad: gauges(ctx).map((g) => g.title) };
  },

  async feedback_mode_persists_per_field() {
    const ctx = await boot();
    const sheet = await openTakeSettings(ctx.window, ctx.click);
    const group = sheet.querySelector('[role="group"][aria-label="Feedback"]');
    const control = text(group);
    const label = text(
      group.closest('.va-take-settings__section').querySelector('.va-take-settings__label')
    );
    const guideNote = text(ctx.ui.feedbackNote);
    await ctx.click(ctx.ui.feedbackButtons.blind);
    return {
      control,
      label,
      guideNote,
      blindNote: text(ctx.ui.feedbackNote),
      dataFb: ctx.ui.main.getAttribute('data-fb'),
      pressed: ctx.ui.feedbackButtons.blind.getAttribute('aria-pressed'),
      patches: ctx.callsOf('patchPreferences').map((args) => args[0]),
    };
  },

  async manual_carryover_pick_practices_blind() {
    const ctx = await boot({ bodies: guidedBodies() });
    await ctx.pick('carryover-prompt');
    const picked = {
      dataFb: ctx.ui.main.getAttribute('data-fb'),
      blindPressed: ctx.ui.feedbackButtons.blind.getAttribute('aria-pressed'),
    };
    await ctx.takeToRecap();
    await ctx.click(ctx.ui.saveBtn);
    const record = lastRecord(ctx);
    return {
      picked,
      record: {
        feedback_mode: record.feedback_mode,
        stage_kind: record.stage_kind,
        plan_id: record.plan_id,
      },
    };
  },

  // Each gauge at rest, from Start with nothing heard (armed), and live: the phase, the name row,
  // the placeholder or the number, the pill and the notes with the phases they show in.
  async gauges_move_from_idle_to_armed_to_live() {
    const bodies = {
      preferences: {
        ...defaultBootBodies().preferences,
        layout: { practice: [{ id: 'ring', type: 'ring', fields: ['f0', 'formant_dispersion'] }] },
      },
    };
    const ctx = await boot({ bodies });
    const read = () =>
      ctx.state.gauges.map((g) => ({
        phase: g.view.root.getAttribute('data-phase'),
        name: text(g.root.querySelector('.lg-name__label')),
        explain: g.root.querySelector('.lg-name .va-explain')?.getAttribute('aria-label') ?? null,
        placeholder: text(g.root.querySelector('.lg-placeholder')),
        number: text(g.hz),
        pill: text(g.pill),
        notes: [...g.root.querySelectorAll('.lg-note')].map((n) => [
          n.getAttribute('data-when'),
          text(n),
        ]),
      }));
    const idle = read();
    const edit = bandLine(ctx.ui, 'edit');
    const editLink = [text(edit), edit.getAttribute('href'), edit.getAttribute('aria-label')];
    await ctx.startTake();
    const armed = read();
    await ctx.sing([200, 200, 200, 200], { resonance: { formant_dispersion_hz: 1234 } });
    ctx.clock.now += 200;
    await ctx.sing([200], { resonance: { formant_dispersion_hz: 1234 } });
    return { idle, editLink, armed, live: read() };
  },

  async resonance_readouts() {
    const bodies = {
      preferences: {
        ...defaultBootBodies().preferences,
        layout: { practice: [{ id: 'ring', type: 'ring', fields: ['f0', 'formant_dispersion'] }] },
      },
    };
    const ctx = await boot({ bodies });
    const idle = gauges(ctx);
    await ctx.startTake();
    // 20 ms frames, as the server sends them: the resonance window spans 3 s of voiced time.
    const tone = { frame: { duration_s: 0.02 }, resonance: { formant_dispersion_hz: 1234 } };
    await ctx.sing([200, 200, 200, 200, 200, 200, 200], tone);
    // The pill names a state once it has held 150 ms.
    ctx.clock.now += 200;
    await ctx.sing([200], tone);
    const liveHz = gauges(ctx);
    // What the page shows, leaving out the spoken live regions.
    const shownText = (node) =>
      node.nodeType === 3
        ? node.textContent
        : node.classList?.contains('va-visually-hidden')
          ? ''
          : [...node.childNodes].map(shownText).join('');
    const pageText = shownText(ctx.window.document.body);
    await ctx.M.prefs.patch({ display: { resonance_unit: 'vtl_cm' } });
    await drain();
    ctx.clock.now += 5_000; // past the spoken readout's minimum gap
    ctx.client.cb.onPacket(voiced(200, { resonance: { formant_dispersion_hz: 1234 } }));
    await drain();
    return {
      idle,
      liveHz,
      liveCm: gauges(ctx),
      noBandMentions: pageText.split('rougher estimate').length - 1,
    };
  },

  // The server keeps sending a resonance value for a few hundred ms after the voice stops (its
  // trailing window still holds voiced frames). Silent packets carrying 1600 Hz, and the onset
  // frame the voicing gate refuses, must leave the 1000 Hz readout, trace and saved median untouched.
  async silent_frames_add_nothing_to_resonance() {
    const bodies = {
      preferences: {
        ...defaultBootBodies().preferences,
        layout: { practice: [{ id: 'ring', type: 'ring', fields: ['formant_dispersion'] }] },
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
    ctx.client.cb.onStopped('job-1');
    await drain();
    await ctx.click(ctx.ui.skipRatingBtn);
    await ctx.click(ctx.ui.saveBtn);
    return {
      voicedTrace,
      afterSilence,
      afterSilenceGauge,
      resumed,
      savedMedian: lastRecord(ctx).median_dispersion_hz,
    };
  },

  // Real packets are 20 ms apart, and a silent stretch lasts seconds of wall-clock time. Four
  // 1200 Hz frames, then three 800 Hz frames, then 3.2 s of silence: every reading painted during
  // the silence must show the voiced median 1200 Hz, faded once the voice has been gone 600 ms,
  // and the frames from before the silence stay in the estimate when the voice comes back.
  async silence_leaves_the_resonance_median_where_the_voice_left_it() {
    const bodies = {
      preferences: {
        ...defaultBootBodies().preferences,
        layout: { practice: [{ id: 'ring', type: 'ring', fields: ['formant_dispersion'] }] },
      },
    };
    const ctx = await boot({ bodies });
    await ctx.startTake();
    const frame = { duration_s: 0.02 };
    const packet = (hz) => {
      ctx.client.cb.onPacket(
        hz == null
          ? { frame: { ...silent().frame, ...frame } }
          : voiced(200, { frame, resonance: { formant_dispersion_hz: hz } })
      );
      ctx.clock.now += 20;
    };
    const reading = () => {
      const [g] = gauges(ctx);
      return {
        numeral: g.numeral,
        pill: g.pill,
        voiced: ctx.state.gauges[0].view.root.getAttribute('data-voiced'),
      };
    };
    // The onset frame is refused, so seven frames count: median 1200.
    for (const hz of [1200, 1200, 1200, 1200, 1200, 800, 800, 800]) packet(hz);
    await drain();
    const voicedReading = reading();
    // Paint after every silent packet, as the browser does, and keep each distinct reading.
    const shown = new Set();
    const silence = async (n) => {
      for (let i = 0; i < n; i++) {
        packet(null);
        await drain();
        shown.add(JSON.stringify(reading()));
      }
    };
    await silence(15);
    const shortGap = [...shown].map((r) => JSON.parse(r));
    shown.clear();
    await silence(145);
    const longSilence = [...shown].map((r) => JSON.parse(r));
    packet(1200); // refused onset frame
    packet(1200);
    await drain();
    return { voicedReading, shortGap, longSilence, resumed: reading() };
  },

  // The band line reads "Your band" for the profile's band and "Your custom band" for an override.
  async target_line_follows_overrides() {
    const ctx = await boot();
    const line = () => ({
      label: text(bandLine(ctx.ui, 'label')),
      value: text(bandLine(ctx.ui, 'value')),
    });
    const profile = line();
    const edit = bandLine(ctx.ui, 'edit');
    const editLinks = [
      [edit.textContent, edit.getAttribute('href'), edit.getAttribute('aria-label')],
    ];
    await ctx.M.prefs.patch({ target_overrides: { pitch: { low: 170, high: 240 } } });
    await drain();
    return { profile, custom: line(), editLinks };
  },
};
