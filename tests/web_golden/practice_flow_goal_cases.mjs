// Goal cases for practice_flow.mjs: a goal saved in Settings brings its cues to Practice, and
// the browser build paints a chosen goal's targets without the analysis runtime.
// practice_flow.mjs runs them with its own cases; tests/test_web/test_practice_targets_js.py
// asserts on them.

import { IDBFactory } from 'fake-indexeddb';

import { bandLine, boot, drain, profileCore, text } from './practice_flow_fixture.mjs';
import { goalServer, goalView, saveGoalInSettings } from './practice_goal_fixture.mjs';

export const GOAL_CASES = {
  // Settings saves a goal while Practice is hidden; showing Practice again in
  // the same page brings that goal's cues and plan.
  async a_goal_saved_in_settings_brings_its_cues() {
    const server = goalServer();
    const ctx = await boot({ ops: server.ops });
    const before = await goalView(ctx);
    await saveGoalInSettings(ctx, 'Masculine reference');
    await ctx.navigate('practice');
    return { before, after: await goalView(ctx), requests: server.requests() };
  },

  // Leaving Practice mid-take stops it, but the stop's round trip can still
  // be finishing when Practice is shown again with a goal saved in Settings:
  // the list stays until the take ends and its recap is discarded, then
  // switches to the new goal.
  async a_goal_saved_in_settings_waits_for_the_take() {
    const server = goalServer();
    const ctx = await boot({ ops: server.ops });
    await ctx.pick('resonance-target');
    await ctx.startTake();
    await ctx.sing([200, 200, 200, 200]);
    await saveGoalInSettings(ctx, 'Masculine reference');
    await ctx.navigate('practice');
    const finishing = {
      cue: text(ctx.ui.cueText),
      exercise: ctx.ui.exerciseSelect.value,
      requests: server.requests(),
    };
    ctx.client.cb.onStopped('job-1');
    await drain();
    const ended = { cue: text(ctx.ui.cueText), requests: server.requests() };
    const recapExercise = ctx.state.lastSummary.exerciseTitle;
    await ctx.discard();
    return {
      finishing,
      ended,
      recapExercise,
      discarded: { cue: text(ctx.ui.cueText), requests: server.requests() },
    };
  },

  // The browser build on a device without the analysis runtime: every runtime
  // operation fails the way an absent runtime does, and is counted.
  async targets_paint_without_the_runtime() {
    const runtimeCalls = [];
    const files = new Map();
    const ctx = await boot({
      application: async (M, window) => {
        const absent = (name) => async () => {
          runtimeCalls.push(name);
          throw new M.ApplicationError(
            'RUNTIME_NOT_DOWNLOADED',
            'The analysis runtime is not downloaded.'
          );
        };
        const store = await M.openBrowserStore({
          indexedDB: new IDBFactory(),
          channel: null,
          locks: null,
          blobs: {
            async put(id, blob) {
              files.set(id, blob);
            },
            async get(id) {
              return files.get(id);
            },
            async remove(id) {
              files.delete(id);
            },
            async keys() {
              return [...files.keys()];
            },
          },
        });
        // The feminine reference, chosen in first run. The store accepts only plain objects of the
        // page's realm, and the harness's structuredClone (Node's) returns objects of Node's realm.
        const nodeClone = window.structuredClone;
        window.structuredClone = (value) => window.JSON.parse(JSON.stringify(value));
        await store.putSetting(
          'app-config',
          window.JSON.parse('{"goal_profile": "feminine_reference", "goal_profile_chosen": true}')
        );
        window.structuredClone = nodeClone;
        return M.createBrowserApplication({
          core: profileCore,
          store,
          identity: { id: 'absent-runtime', version: '1' },
          runtime: {
            analyze: absent('analyze'),
            presentReport: absent('presentReport'),
            cancel() {},
            dispose() {},
          },
          exercises: absent('exercises'),
        });
      },
    });
    await drain();
    const practice = {
      targetText: text(bandLine(ctx.ui, 'value')),
      exercises: ctx.ui.exerciseSelect.options.length - 1,
    };
    return { practice, runtimeCalls };
  },
};
