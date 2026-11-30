// Exercise-scoring cases for practice_flow.mjs: what a take's recap reports for
// the exercise it was scored against. practice_flow.mjs runs them with its own
// cases; tests/test_web/test_practice_exercise_flow_js.py asserts on them.

import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  boot,
  drain,
  exerciseScore,
  guidedBodies,
  lastRecord,
  recapNumbers,
  text,
  voiced,
} from './practice_flow_fixture.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
// The served Pitch stair at 168/180/192 Hz with a 16 Hz tolerance (unscored-narrow-span).
const NARROW_STAIR = JSON.parse(
  readFileSync(resolve(HERE, '..', 'fixtures/web/surfaces/practice_narrow_contour.json'), 'utf8')
).fetch.exercises.items[0];

// The same Pitch stair at 120/180/270 Hz, wide enough to be served scored.
const WIDE_STAIR = {
  ...NARROW_STAIR,
  separation_policy: 'scored',
  targets: [120, 180, 270, 180, 120].map((value, i) => ({ time_s: i * 2.5, value })),
};

// Take `exerciseId` with five scored frames, discard it, then take and save
// Resonance target, which the library serves unscored.
async function contourTakeThenResonanceTarget(exerciseId) {
  const bodies = guidedBodies();
  bodies.exercises.items.push(WIDE_STAIR);
  const ctx = await boot({ bodies });
  await ctx.pick(exerciseId);
  await ctx.startTake();
  // The voicing-onset gate drops the first frame; the other four score 3 of 4.
  [true, true, false, true, true].forEach((within, i) => {
    ctx.client.cb.onPacket(voiced(191, { exercise: exerciseScore(exerciseId, i, within) }));
  });
  await drain();
  const contourStats = await stopAndReadStats(ctx, 'job-1');
  await ctx.discard();
  await ctx.pick('resonance-target');
  await ctx.startTake();
  [1100, 1110, 1090].forEach((hz) => {
    ctx.client.cb.onPacket(voiced(200, { resonance: { formant_dispersion_hz: hz } }));
  });
  await drain();
  const resonanceStats = await stopAndReadStats(ctx, 'job-2');
  await ctx.click(ctx.ui.saveBtn);
  const record = lastRecord(ctx);
  return {
    contourStats,
    resonanceStats,
    savedExercise: record.exercise_id,
    savedAdherence: record.exercise_adherence,
  };
}

// Stop the running take after 10 s, show its numbers with Skip rating and return its stat cells.
async function stopAndReadStats(ctx, jobId) {
  ctx.clock.now += 10_000;
  await ctx.click(ctx.ui.transportBtn);
  ctx.client.cb.onStopped(jobId);
  await drain();
  await ctx.click(ctx.ui.skipRatingBtn);
  return recapNumbers(ctx.ui);
}

export const EXERCISE_CASES = {
  async resonance_exercise_scores_against_its_dispersion_range() {
    // No served exercise scores resonance; this one is Resonance target with scoring on and a
    // constant 1100 Hz target, tolerance 90.
    const bodies = guidedBodies();
    Object.assign(
      bodies.exercises.items.find((item) => item.id === 'resonance-target'),
      {
        scoring_enabled: true,
        tolerance: 90,
        targets: [
          { time_s: 0, value: 1100 },
          { time_s: 10, value: 1100 },
        ],
      }
    );
    const ctx = await boot({ bodies });
    await ctx.pick('resonance-target');
    const take = async (jobId) => {
      await ctx.startTake();
      [1100, 1110, 1090, 1400, 1105].forEach((hz, i) => {
        const score = {
          ...exerciseScore('resonance-target', i, hz < 1200),
          metric: 'formant_dispersion_hz',
          target_value: 1100,
          observed_value: hz,
        };
        ctx.client.cb.onPacket(
          voiced(200, { resonance: { formant_dispersion_hz: hz }, exercise: score })
        );
      });
      await drain();
      ctx.clock.now += 10_000;
      await ctx.click(ctx.ui.transportBtn);
      ctx.client.cb.onStopped(jobId);
      await drain();
    };
    await take('job-1');
    const headlineBeforeRating = text(ctx.ui.summaryHeadline);
    await ctx.click(ctx.ui.skipRatingBtn);
    const headline = text(ctx.ui.summaryHeadline);
    const stats = recapNumbers(ctx.ui);
    await ctx.discard();
    await take('job-2');
    return { headlineBeforeRating, headline, stats, nextHeadline: text(ctx.ui.summaryHeadline) };
  },

  async narrow_stair_then_resonance_target() {
    const bodies = guidedBodies();
    bodies.exercises.items.push(NARROW_STAIR);
    const ctx = await boot({ bodies });
    await ctx.pick('pitch-stair');
    await ctx.startTake();
    [0, 2.5, 5].forEach((t) => {
      const score = {
        ...exerciseScore('pitch-stair', t, false),
        observed_value: 180,
        error: null,
        reason: 'steps too close to score',
      };
      ctx.client.cb.onPacket(voiced(180, { exercise: score }));
    });
    await drain();
    const stairStats = await stopAndReadStats(ctx, 'job-1');
    await ctx.discard();
    await drain();
    await ctx.pick('resonance-target');
    await ctx.startTake();
    [1100, 1110, 1090].forEach((hz) => {
      ctx.client.cb.onPacket(voiced(200, { resonance: { formant_dispersion_hz: hz } }));
    });
    await drain();
    const resonanceStats = await stopAndReadStats(ctx, 'job-2');
    return { stairStats, resonanceStats, resonanceHeadline: text(ctx.ui.summaryHeadline) };
  },

  async scored_stair_then_resonance_target() {
    return contourTakeThenResonanceTarget('pitch-stair');
  },

  // Phrase is served band-only: every voiced frame carries the band reason
  // and no verdict, as the server streams it for a flat 164 Hz voice.
  async phrase_scored_on_the_band() {
    const ctx = await boot({ bodies: guidedBodies() });
    await ctx.pick('phrase-read');
    await ctx.startTake();
    [0, 1, 2, 3].forEach((t) => {
      const score = {
        ...exerciseScore('phrase-read', t, false),
        observed_value: 164,
        error: null,
        reason: 'scored on the target band',
      };
      ctx.client.cb.onPacket(voiced(164, { exercise: score }));
    });
    await drain();
    const { contourStrip, contourLabel, contourPct, contourTarget, contourTrace } = ctx.ui;
    const strip = {
      shown: contourStrip.style.display !== 'none',
      label: text(contourLabel),
      readout: text(contourPct),
      target: contourTarget.getAttribute('d'),
      targetFill: contourTarget.getAttribute('fill'),
      targetStrokeOpacity: contourTarget.getAttribute('stroke-opacity'),
      trace: contourTrace.getAttribute('d'),
      targetUnderTrace: contourTarget.nextElementSibling === contourTrace,
    };
    // The headline's band share shows with the numbers.
    const stats = await stopAndReadStats(ctx, 'job-1');
    const headline = text(ctx.ui.summaryHeadline);
    await ctx.click(ctx.ui.saveBtn);
    const record = lastRecord(ctx);
    return {
      strip,
      stats,
      headline,
      savedExercise: record.exercise_id,
      savedAdherence: record.exercise_adherence,
    };
  },

  // The warmup is scored although its strip stays hidden.
  async warmup_then_resonance_target() {
    return contourTakeThenResonanceTarget('sovte-warmup');
  },
};
