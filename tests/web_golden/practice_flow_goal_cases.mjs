// Goal cases for practice_flow.mjs: Practice with no goal profile chosen asks for one, and a
// goal chosen in place or saved in Settings brings its cues. practice_flow.mjs runs them with
// its own cases; tests/test_web/test_practice_targets_js.py asserts on them.

import { defaultBootBodies } from "./boot-fetch.mjs";
import {
  boot, deferred, drain, goalServer, goalView, guidedBodies, saveGoalInSettings, shown, text, warnLogs,
} from "./practice_flow_fixture.mjs";

export const GOAL_CASES = {
  // No goal profile chosen yet: Practice asks for one in place of the
  // cockpit, saves the pick through updateConfig, then shows the targets.
  async first_visit_asks_for_a_goal() {
    const profiles = [
      ["feminine_reference", "Feminine reference"], ["masculine_reference", "Masculine reference"],
      ["androgynous_reference", "Androgynous reference"], ["custom_tracking_only", "Tracking only (no target)"],
    ].map(([key, display_name]) => ({ key, display_name, target_bands: {}, target_labels: {}, target_directions: {} }));
    const updates = deferred();
    const ctx = await boot({
      bodies: { config: { ...defaultBootBodies().config, goal_profile_chosen: false } },
      ops: {
        getProfiles: () => Promise.resolve({ profiles, default_profile: "feminine_reference" }),
        updateConfig: (update) => updates.promise.then(() => {
          ctx.bodies.config = { ...ctx.bodies.config, ...update, goal_profile_chosen: true };
          return JSON.parse(JSON.stringify(ctx.bodies.config));
        }),
      },
    });
    const view = () => ({
      asked: shown(ctx.ui.goalChoice), mainShown: shown(ctx.ui.main), barShown: shown(ctx.ui.bar),
    });
    const buttons = [...ctx.ui.goalChoiceButtons.querySelectorAll("button")];
    const asking = {
      ...view(),
      heading: text(ctx.ui.goalChoice.querySelector("h1")),
      buttons: buttons.map(text),
    };
    await ctx.click(buttons[1]);
    const saving = { ...view(), disabled: buttons.every((b) => b.disabled) };
    updates.resolve();
    await drain();
    const chosen = { ...view(), targetText: text(ctx.ui.targetText), provenance: text(ctx.ui.pitchProvenance) };
    // The real PUT clears the 5 s /config read cache; this fake does not, so let it expire.
    ctx.clock.now += 6000;
    await ctx.navigate("home");
    await ctx.navigate("practice");
    return { asking, saving, chosen, revisit: view(), updates: ctx.callsOf("updateConfig") };
  },

  async a_failed_goal_save_asks_again() {
    const ctx = await boot({
      bodies: { config: { ...defaultBootBodies().config, goal_profile_chosen: false } },
      ops: {
        getProfiles: () => Promise.resolve({ profiles: [{ key: "feminine_reference", display_name: "Feminine reference", target_bands: {}, target_labels: {}, target_directions: {} }], default_profile: "feminine_reference" }),
        updateConfig: () => Promise.reject(new Error("HTTP 500")),
      },
    });
    const button = ctx.ui.goalChoiceButtons.querySelector("button");
    await ctx.click(button);
    return {
      asked: shown(ctx.ui.goalChoice), mainShown: shown(ctx.ui.main), error: text(ctx.ui.goalChoiceError),
      disabled: button.disabled, warned: warnLogs(ctx).some((w) => w.includes("Practice goal choice failed to save")),
    };
  },

  async unloadable_goals_say_so() {
    const ctx = await boot({
      bodies: { config: { ...defaultBootBodies().config, goal_profile_chosen: false } },
      ops: { getProfiles: () => Promise.reject(new Error("HTTP 500")) },
    });
    return {
      asked: shown(ctx.ui.goalChoice), mainShown: shown(ctx.ui.main), error: text(ctx.ui.goalChoiceError),
      warned: warnLogs(ctx).some((w) => w.includes("Practice goal profiles failed to load")),
    };
  },

  // The plan and cues follow the goal profile, so a goal chosen in-page
  // refetches the exercise list; the list asked for before the choice,
  // answering late, must not put the old goal's cues back.
  async a_goal_chosen_in_page_brings_its_cues() {
    const library = (resonanceCue, rationale) => {
      const body = guidedBodies().exercises;
      body.items.find((item) => item.id === "resonance-target").cue = resonanceCue;
      body.session_plan.rationale = rationale;
      return body;
    };
    const libraries = {
      feminine_reference: library("Keep it bright.", "today leans brighter."),
      masculine_reference: library("Let it go warm and dark.", "today leans darker."),
    };
    const first = deferred();
    let goal = "feminine_reference";
    let requests = 0;
    const ctx = await boot({
      bodies: { config: { ...defaultBootBodies().config, goal_profile_chosen: false } },
      ops: {
        getProfiles: () => Promise.resolve({
          profiles: [["feminine_reference", "Feminine reference"], ["masculine_reference", "Masculine reference"]]
            .map(([key, display_name]) => ({ key, display_name, target_bands: {}, target_labels: {}, target_directions: {} })),
          default_profile: "feminine_reference",
        }),
        updateConfig: (update) => {
          goal = update.goal_profile;
          return Promise.resolve({ ...defaultBootBodies().config, goal_profile: goal, goal_profile_chosen: true });
        },
        getExercises: () => {
          requests += 1;
          const body = JSON.parse(JSON.stringify(libraries[goal]));
          return requests === 1 ? first.promise.then(() => body) : Promise.resolve(body);
        },
      },
    });
    const view = async () => {
      await ctx.pick("resonance-target");
      const cue = text(ctx.ui.cueText);
      await ctx.click(ctx.ui.sessionEntryBtn);
      return { cue, plan: text(ctx.ui.sessionContext), options: ctx.ui.exerciseSelect.options.length - 1 };
    };
    await ctx.click(ctx.ui.goalChoiceButtons.querySelector('[data-profile="masculine_reference"]'));
    const chosen = await view();
    first.resolve();
    await drain();
    return { chosen, afterStaleReply: await view(), requests };
  },

  // Settings saves a goal while Practice is hidden; showing Practice again in
  // the same page brings that goal's cues and plan.
  async a_goal_saved_in_settings_brings_its_cues() {
    const server = goalServer();
    const ctx = await boot({ ops: server.ops });
    const before = await goalView(ctx);
    await saveGoalInSettings(ctx, "Masculine reference");
    await ctx.navigate("practice");
    return { before, after: await goalView(ctx), requests: server.requests() };
  },

  // Leaving Practice mid-take stops it, but the stop's round trip can still
  // be finishing when Practice is shown again with a goal saved in Settings:
  // the list stays until the take ends, then switches to the new goal.
  async a_goal_saved_in_settings_waits_for_the_take() {
    const server = goalServer();
    const ctx = await boot({ ops: server.ops });
    await ctx.pick("resonance-target");
    await ctx.startTake();
    await ctx.sing([200, 200, 200, 200]);
    await saveGoalInSettings(ctx, "Masculine reference");
    await ctx.navigate("practice");
    const finishing = {
      cue: text(ctx.ui.cueText),
      exercise: ctx.ui.exerciseSelect.value,
      requests: server.requests(),
    };
    ctx.client.cb.onStopped("job-1");
    await drain();
    return {
      finishing,
      ended: { cue: text(ctx.ui.cueText), requests: server.requests() },
      recapExercise: ctx.state.lastSummary.exerciseTitle,
    };
  },

  async a_chosen_goal_is_not_asked_again() {
    const ctx = await boot();
    return { asked: shown(ctx.ui.goalChoice), mainShown: shown(ctx.ui.main) };
  },
};
