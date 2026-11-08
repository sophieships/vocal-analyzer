// Goal fixtures for the Practice harnesses: a fake server whose exercise list follows the saved
// goal, the view of a goal's cue and plan, and choosing a goal in Settings.

import { defaultBootBodies } from "./boot-fetch.mjs";
import { guidedBodies, text } from "./practice_flow_fixture.mjs";

// A fake server whose exercise list follows the saved goal: each goal's
// library carries its own Resonance Target cue and plan rationale.
// `edit[goal]` changes that goal's library further.
export function goalServer(edit = {}) {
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
  for (const [goal, change] of Object.entries(edit)) change(libraries[goal]);
  let goal = "feminine_reference";
  let requests = 0;
  const config = () => ({ ...defaultBootBodies().config, goal_profile: goal, goal_profile_chosen: true });
  return {
    requests: () => requests,
    ops: {
      getConfig: () => Promise.resolve(config()),
      getProfiles: () => Promise.resolve({
        profiles: [["feminine_reference", "Feminine reference"], ["masculine_reference", "Masculine reference"]]
          .map(([key, display_name]) => ({ key, display_name, target_bands: {}, target_labels: {}, target_directions: {} })),
        default_profile: "feminine_reference",
      }),
      updateConfig: (update) => {
        goal = update.goal_profile || goal;
        return Promise.resolve(config());
      },
      getExercises: () => {
        requests += 1;
        return Promise.resolve(JSON.parse(JSON.stringify(libraries[goal])));
      },
    },
  };
}

// The Resonance Target cue and the guided plan's rationale Practice shows.
export async function goalView(ctx) {
  await ctx.pick("resonance-target");
  const cue = text(ctx.ui.cueText);
  await ctx.click(ctx.ui.sessionEntryBtn);
  return { cue, plan: text(ctx.ui.sessionContext) };
}

// Open Settings and choose the profile named `label`, which saves it.
export async function saveGoalInSettings(ctx, label) {
  await ctx.navigate("settings");
  const radio = [...ctx.window.document.querySelectorAll('[role="radio"]')]
    .find((node) => node.querySelector(".va-radio__label").textContent === label);
  await ctx.click(radio);
}
