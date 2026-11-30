// The Practice surface with the adaptive pitch target: a catalog library at a given anchor, a fake
// preferences store that records every patch, and a singer that streams cents-scored frames.
import { readFileSync } from 'node:fs';
import { boot, drain, plain } from './practice-registry-fixture.mjs';

const catalog = JSON.parse(
  readFileSync(new URL('../../web/app/application/catalog.json', import.meta.url))
);

// The catalog's library with the held-note targets at `anchor` from `source`.
export function library(anchor, source) {
  const lib = structuredClone(catalog.exercises.feminine_reference);
  Object.assign(lib.profile, {
    pitch_anchor_hz: anchor,
    pitch_anchor_source: source,
    history_count: source === 'history' ? 3 : 0,
  });
  for (const item of lib.items) {
    if (item.kind === 'chant' || item.kind === 'constant_pitch')
      item.targets = item.targets.map((point) => ({ ...point, value: anchor }));
  }
  return lib;
}

// `exercise` is the held-note exercise picked; `edit` changes the served library before it loads.
export async function setup(
  t,
  {
    anchor = 180,
    source = 'history',
    goal = [200, 260],
    pitch = undefined,
    exercise = 'chant',
    edit = () => {},
  } = {}
) {
  const c = await boot(t);
  c.bodies.sessions.targets.pitch = goal && { low: goal[0], high: goal[1] };
  let prefs = { ...c.bodies.preferences, target_overrides: pitch ? { pitch } : {} };
  c.bodies.preferences = prefs;
  c.patches = [];
  c.patchFails = 0;
  c.library = library(anchor, source);
  edit(c.library);
  c.exerciseFails = 0;
  c.M.application.getPreferences = async () => structuredClone(prefs);
  c.M.application.patchPreferences = async (body) => {
    c.patches.push(plain(body));
    if (c.patchFails) {
      c.patchFails--;
      throw new Error('preferences unavailable');
    }
    const overrides = { ...prefs.target_overrides };
    for (const [key, value] of Object.entries(body.target_overrides ?? {})) {
      if (value === null) delete overrides[key];
      else overrides[key] = value;
    }
    prefs = { ...prefs, target_overrides: overrides };
    return structuredClone(prefs);
  };
  c.M.application.getExercises = async () => {
    if (c.exerciseFails) {
      c.exerciseFails--;
      throw new c.M.ApplicationError('HTTP_503', 'Service unavailable', 503);
    }
    return structuredClone(c.library);
  };
  await c.M.prefs.reload();
  await c.activate();
  await c.pick(exercise);
  return c;
}

// `runs` of [count, cents, within]; a leading frame the voicing gate drops, then 0.02 s frames, each
// scored in the take's error unit.
export function sing(c, ...runs) {
  const take = c.hooks.state.take,
    target = take.target.anchor_hz,
    unit = take.score_method.error_unit;
  const frames = [[1, runs[0][1], runs[0][2]], ...runs].flatMap(([count, cents, within]) =>
    Array(count).fill([cents, within])
  );
  frames.forEach(([cents, within], i) => {
    const observed = target * 2 ** (cents / 1200),
      t = i * 0.02;
    c.clients.at(-1).cb.onPacket({
      frame: { voiced: true, f0_hz: observed, duration_s: 0.02, rms_dbfs: -20, timestamp_s: t },
      exercise: {
        exercise_id: take.exercise.id,
        metric: 'pitch_hz',
        observed_value: observed,
        target_value: target,
        error: unit === 'cents' ? cents : observed - target,
        error_unit: unit,
        within_target: within,
        score: within ? 1 : 0,
        reasons: [],
        timestamp_s: t,
      },
    });
  });
}

export const numbers = (c) => c.hooks.ui.recapNumbers.textContent;
export const decision = (c) => c.hooks.ui.recapDecision.textContent;
export const recapText = (c) => c.hooks.ui.main.querySelector('[data-block="summary"]').textContent;
export const extras = (c) => c.hooks.ui.extras.textContent;
export const reveal = async (c) => {
  await c.click(c.hooks.ui.skipRatingBtn);
  await drain();
};
export const button = (c, text) =>
  [...c.hooks.ui.main.querySelectorAll('button')].find(
    (node) => node.textContent === text && !node.hidden
  );

export async function qualifyingTake(c, id) {
  await c.start();
  sing(c, [320, 0, true], [80, 200, false]);
  await c.stop(id);
}
