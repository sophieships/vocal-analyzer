// The golden scenario of cents scoring and the adaptive pitch target on the Practice surface,
// with DOM goldens of the recap and the target block under the stage at each decision. The same loop runs in a real
// browser against the installed app (tests/e2e/adaptive-target-installed.spec.mjs) and the browser
// release (tests/e2e/runtime/adaptive-target.spec.mjs); here the frames are exact, so the numbers
// are too. Regenerate the goldens with `make web-golden-update` and review their diff.
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync } from 'node:fs';
import test from 'node:test';
import { serialize } from '../web_golden/serialize.mjs';
import { drain } from './practice-registry-fixture.mjs';
import {
  button,
  extras,
  decision,
  library,
  qualifyingTake,
  recapText,
  reveal,
  setup,
  sing,
} from './practice-pitch-target-fixture.mjs';

const GOLDEN = new URL('../fixtures/web/practice_target_golden/', import.meta.url);

// The recap and the blocks under the stage, against tests/fixtures/web/practice_target_golden/<name>.html.
function golden(c, name) {
  const main = c.hooks.ui.main;
  const html =
    serialize(main.querySelector('[data-block="summary"]')) + serialize(c.hooks.ui.extras);
  const file = new URL(`${name}.html`, GOLDEN);
  if (process.env.UPDATE_GOLDEN === '1') writeFileSync(file, html);
  assert.equal(
    html,
    readFileSync(file, 'utf8'),
    `${name}.html differs; regenerate with make web-golden-update and review the diff`
  );
}

const deltas = (c) => [...c.hooks.ui.recapDelta.children].map((node) => node.textContent);

// Pitch stair at the saved 185.3 Hz anchor and 12 Hz either side, served unscored: steps 173.3 and
// 197.3 Hz lie within ±155 cents of each other.
function narrowStair(lib) {
  const stair = lib.items.find((item) => item.id === 'pitch-stair');
  stair.separation_policy = 'unscored-narrow-span';
  stair.targets = [173.3, 185.3, 197.3, 185.3, 173.3].map((value, i) => ({
    time_s: i * 2.5,
    value,
  }));
}

test("the adaptive target offers, steps, holds and is kept across one learner's takes", async (t) => {
  const c = await setup(t, { source: 'default', goal: [200, 260] });
  // The fake server lists the saved takes newest first.
  c.M.application.listPracticeRecords = async () => ({
    items: c.creates.map((body) => ({ ...body, id: body.record_id })).reverse(),
  });

  // First use: the 180 Hz default anchor. 3 s centered 701.955 cents under it (120 Hz) offers 120 Hz
  // once the rating is skipped; keeping the default and discarding write nothing.
  assert.match(extras(c), /Default anchor \(180 Hz\)/);
  await c.start();
  sing(c, [150, -701.955, false]);
  await c.stop('take-1');
  assert.equal(decision(c), '');
  assert.doesNotMatch(recapText(c), /\d%|cents|120 Hz/);
  await reveal(c);
  assert.equal(
    decision(c),
    'Your pitch sat near 120 Hz in this take.Use 120 Hz as my starting targetKeep the default 180 Hz'
  );
  golden(c, 'first-use-offer');
  await c.click(button(c, 'Keep the default 180 Hz'));
  assert.equal(decision(c), 'Next take: target stays at 180 Hz (you kept the default)');
  await c.discard();
  assert.deepEqual([c.patches, c.creates], [[], []]);

  // The learner's recordings put the anchor at 180 Hz. A take with 4 in 5 frames on the target and a
  // centered median proposes 180 · 2^(50/1200) = 185.2744 Hz, shown as 185.3 Hz; discarded, it writes
  // nothing.
  c.library = library(180, 'history');
  await c.hooks.loadExercises(true);
  await c.pick('chant');
  assert.match(extras(c), /Anchor from your recordings \(180 Hz\)/);
  await qualifyingTake(c, 'take-2');
  assert.equal(decision(c), "Saving can move the next take's target.Keep today's target");
  await reveal(c);
  assert.equal(
    decision(c),
    "Next take: target steps up to 185.3 Hz when you saveKeep today's target"
  );
  golden(c, 'step-proposal');
  await c.discard();
  assert.deepEqual([c.patches, c.creates], [[], []]);

  // Saved, the same take writes 185.3 Hz with the step's context and the list reloads at it. Its
  // 400 scored frames are 320 at 0 and 80 at +200 cents: median 0, both quartiles 0, 8 s scored.
  await qualifyingTake(c, 'take-3');
  await reveal(c);
  assert.deepEqual(deltas(c), ['No earlier pitch reading with these settings.']);
  c.library = library(185.3, 'saved');
  await c.click(c.hooks.ui.saveBtn);
  await drain();
  assert.equal(c.patches.length, 1);
  const { step_context, ...pitch } = c.patches[0].target_overrides.pitch;
  assert.deepEqual(pitch, { anchor: 185.3 });
  const [first] = c.creates;
  assert.deepEqual(JSON.parse(step_context), {
    initial_anchor_hz: 180,
    goal_fingerprint: first.context.target.goal_fingerprint,
    goal_low_hz: 200,
    goal_high_hz: 260,
    goal_direction: null,
  });
  assert.deepEqual(
    [
      first.error_unit,
      first.median_offset,
      first.offset_iqr,
      first.scored_seconds,
      first.context.target.anchor_hz,
    ],
    ['cents', 0, 0, 8, 180]
  );
  assert.match(extras(c), /Saved practice anchor \(185\.3 Hz\)/);
  // 185.3 · 2^(∓95/1200) = 175.4 and 195.8 Hz.
  assert.match(extras(c), /This exercise's target185\.3 Hz ±95 cents, about 175–196 Hz/);
  golden(c, 'saved-step');

  // Scored against 185.3 Hz: 240 frames on it and 160 at +519 cents center the median, but 3 in 5
  // within ±95 cents holds the target. The earlier take's anchor differs, so it is not comparable.
  await c.start();
  assert.equal(c.hooks.state.take.target.anchor_hz, 185.3);
  sing(c, [240, 0, true], [160, 519, false]);
  await c.stop('take-4');
  await reveal(c);
  assert.equal(
    decision(c),
    'Next take: target stays at 185.3 Hz; moving it needs 4 in 5 scored frames within ±95 cents'
  );
  assert.deepEqual(deltas(c), ['No earlier pitch reading with these settings.']);
  golden(c, 'hold-spread');
  await c.click(c.hooks.ui.saveBtn);
  await drain();
  assert.equal(c.patches.length, 1);
  assert.deepEqual(
    [
      c.creates[1].context.target.anchor_hz,
      c.creates[1].median_offset,
      c.creates[1].percent_in_target,
    ],
    [185.3, 0, 60]
  );

  // Qualifying again proposes 185.3 · 2^(50/1200) = 190.7 Hz; kept, the save writes no step. Its
  // median is the comparable take's, and its 80 % on the contour against that take's 60 % reads 20
  // points more.
  await qualifyingTake(c, 'take-5');
  await reveal(c);
  assert.equal(
    decision(c),
    "Next take: target steps up to 190.7 Hz when you saveKeep today's target"
  );
  await c.click(button(c, "Keep today's target"));
  assert.equal(decision(c), "Next take: target stays at 185.3 Hz (you kept today's target)");
  assert.deepEqual(deltas(c), [
    '185 Hz this time, 185 Hz last time.',
    '20 points more on the contour than your last take',
  ]);
  golden(c, 'kept');
  await c.click(c.hooks.ui.saveBtn);
  await drain();
  assert.deepEqual([c.patches.length, c.creates.length], [1, 3]);

  // Pitch stair too narrow for its tolerance: the take is left unscored with the reason.
  c.library = library(185.3, 'saved');
  narrowStair(c.library);
  await c.hooks.loadExercises(true);
  await c.pick('pitch-stair');
  await c.start();
  const stair = c.hooks.state.take.exercise.id;
  for (let i = 0; i < 200; i++) {
    c.clients.at(-1).cb.onPacket({
      frame: { voiced: true, f0_hz: 185.3, duration_s: 0.02, rms_dbfs: -20, timestamp_s: i * 0.02 },
      exercise: {
        exercise_id: stair,
        metric: 'pitch_hz',
        observed_value: 185.3,
        target_value: 185.3,
        error: null,
        error_unit: 'cents',
        within_target: false,
        score: 0,
        reasons: [],
        reason: 'steps too close to score',
        timestamp_s: i * 0.02,
      },
    });
  }
  await c.stop('take-6');
  await reveal(c);
  assert.match(recapText(c), /On the contour—steps too close to score/);
  golden(c, 'narrow-stair');
  await c.discard();
  assert.deepEqual([c.patches.length, c.creates.length], [1, 3]);
});
