// Goal-change cases for practice_recap_flow.mjs: a goal chosen in Settings while a guided take's
// recap waits keeps the old plan until the recap is saved or discarded.
// tests/test_web/test_practice_recap_flow_js.py asserts on them.

import { boot, drain, sessionHeaderView, text } from './practice_flow_fixture.mjs';
import { goalServer, saveGoalInSettings } from './practice_goal_fixture.mjs';

// The masculine library drops the warmup, so its plan, Lower pitch, starts at Pitch glide and has two
// stages, and the picker has no Warmup, straw hum.
function droppedWarmupServer() {
  return goalServer({
    masculine_reference: (body) => {
      body.items = body.items.filter((item) => item.id !== 'sovte-warmup');
      body.session_plan.stages = body.session_plan.stages.filter(
        (stage) => stage.exercise_id !== 'sovte-warmup'
      );
    },
  });
}

// What the session block and the picker show: the session header while a plan is entered, or
// the entry button in free practice.
function planView(ctx) {
  const { ui } = ctx;
  return {
    header: ui.sessionBlock.hidden ? null : sessionHeaderView(ui.sessionHeader),
    entry: ui.sessionEntryBtn.hidden ? null : text(ui.sessionEntryBtn),
    exercise: ui.exerciseSelect.value,
    title: text(ui.exerciseTitle),
  };
}

// After the decision: what shows, then the session once entered again.
async function afterDecision(ctx) {
  const shownNow = planView(ctx);
  await ctx.click(ctx.ui.sessionEntryBtn);
  return { ...shownNow, entered: planView(ctx) };
}

// Enter today's session on stage 1 and take a take on it.
async function guidedTake(ctx) {
  await ctx.click(ctx.ui.sessionEntryBtn);
  await ctx.startTake();
  await ctx.sing([200, 200, 200, 200, 200]);
}

export const RECAP_GOAL_CASES = {
  // The stop is done before Practice shows again: the recap waits, then Save.
  async a_goal_change_waits_for_the_recap_save() {
    const server = droppedWarmupServer();
    const ctx = await boot({ ops: server.ops });
    await guidedTake(ctx);
    const before = planView(ctx);
    await saveGoalInSettings(ctx, 'Masculine reference');
    ctx.client.cb.onStopped('job-1');
    await drain();
    await ctx.navigate('practice');
    const waiting = { ...planView(ctx), requests: server.requests() };
    await ctx.click(ctx.ui.skipRatingBtn);
    await ctx.click(ctx.ui.saveBtn);
    const saved = { requests: server.requests(), ...(await afterDecision(ctx)) };
    const record = ctx.callsOf('createPracticeRecord').at(-1)[0];
    return {
      before,
      waiting,
      saved,
      record: {
        exercise_id: record.exercise_id,
        plan_id: record.plan_id,
        stage_kind: record.stage_kind,
      },
    };
  },

  // The stop is still finalizing when Practice shows again: the recap waits, then Discard.
  async a_goal_change_waits_for_the_recap_discard() {
    const server = droppedWarmupServer();
    const ctx = await boot({ ops: server.ops });
    await guidedTake(ctx);
    await saveGoalInSettings(ctx, 'Masculine reference');
    await ctx.navigate('practice');
    const finishing = {
      finishing: ctx.hooks.take().kind === 'stopping',
      requests: server.requests(),
    };
    ctx.client.cb.onStopped('job-1');
    await drain();
    const waiting = { ...planView(ctx), requests: server.requests() };
    await ctx.discard();
    const discarded = { requests: server.requests(), ...(await afterDecision(ctx)) };
    return { finishing, waiting, discarded };
  },
};
