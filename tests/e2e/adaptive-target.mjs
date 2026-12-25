// The golden run of cents scoring and the adaptive pitch target, shared by the installed app
// (adaptive-target-installed.spec.mjs) and the browser release with the real acoustic runtime
// (runtime/adaptive-target.spec.mjs). Every control is reached with Tab and pressed with a key.
// The microphone is a synthetic voice (toneMicrophone in browsers.mjs) whose pitch each take sets,
// and the live and saved analysis are the real ones, so the cents figures are read with a margin
// and the anchors, which the application rounds to a tenth of a hertz, are read exactly.
//
// A `mode` gives the run its site and what it cannot do through the page alike in both builds:
// - `origin`: the site's URL.
// - `stored(page)`: the stored preferences and practice records, `{ preferences, records }`.
// - `seedHistory(page, file)`: saves the recordings of a backup file as the learner's history.
// - `exportAndImport(page)`: exports a backup after the step and imports it where the step
//   context can be read back; returns the preferences read there.
// - `startTake(page, press)`: presses Start once the take can begin.
import { createHash } from 'node:crypto';
import { test } from '@playwright/test';
import { expect } from './releases.mjs';
import { backupFile, SPEECH_REPORT } from './seed.mjs';

// The two runs: a 390 px phone at 200% text and desktop width at 100%. The application's
// stylesheet fixes the root font size, so the text size is set on the root element (README.md).
const textSize = (percent) => ({
  content: `document.addEventListener('DOMContentLoaded', () => {
  document.documentElement.style.fontSize = '${(percent / 100) * 16}px'; });`,
});
export const RUNS = [
  {
    name: 'a 390 px phone at 200% text',
    viewport: { width: 390, height: 844 },
    textSize: textSize(200),
  },
  { name: 'desktop width', viewport: { width: 1280, height: 800 }, textSize: textSize(100) },
];

// The goal band of the run: above the default 180 Hz anchor, so a qualifying take steps up.
const GOAL = { low: 200, high: 260 };

// A saved recording whose pitch held 178-182 Hz around a median of 180 Hz: the history anchor is
// 180 Hz, and its span, narrower than 24 Hz, puts Pitch stair at the anchor and 12 Hz either
// side, 168/180/192 Hz, steps too close for its ±155-cent tolerance.
export function historyBackup() {
  const result = structuredClone(SPEECH_REPORT);
  Object.assign(result.analysis.pitch, { median: 180, min: 178, max: 182, mean: 180 });
  return backupFile(
    [
      {
        id: 'history-1',
        filename: 'history-1.wav',
        label: null,
        timestamp: '2026-10-01T10:00:00.000Z',
        has_audio: true,
        result,
      },
    ],
    { audio: true }
  );
}

// The body of a browser backup file (web/app/storage/BACKUP.md).
export function backupBody(buffer) {
  const length = buffer.readUInt32BE(8);
  const { body, sha256 } = JSON.parse(buffer.subarray(12, 12 + length).toString('utf8'));
  expect(createHash('sha256').update(body).digest('hex')).toBe(sha256);
  return JSON.parse(body);
}

// Moves focus to `control` the way a keyboard user does: from the control before it, Tab lands on
// it. Then presses `key`.
export async function press(page, control, key = 'Enter') {
  await expect(control).toBeEnabled();
  // A control gone after the check fails here; an action has no time limit of its own.
  await control.focus({ timeout: 10_000 });
  await page.keyboard.press('Shift+Tab');
  await page.keyboard.press('Tab');
  await expect(control).toBeFocused();
  await page.keyboard.press(key);
}

const button = (scope, name) => scope.getByRole('button', { name, exact: true });
const recap = (page) => page.locator('[data-block="summary"]');
// Discard and Save and analyze, in the transport while the recap is up.
const actions = (page) => page.locator('.va-transport__actions');
const decision = (page) => page.locator('.va-target-decision');
const aside = (page) => page.locator('.va-target-provenance');
const deltas = (page) => recap(page).locator('.va-recap__deltas > *');
const rating = (page) =>
  page.getByRole('radiogroup', { name: "How close did that sound to the voice you're building?" });

async function route(page, hash) {
  await page.evaluate((next) => {
    location.hash = next;
  }, hash);
}

// Chooses Feminine reference and sets its pitch band to the run's goal band in Settings.
async function chooseGoal(page) {
  await route(page, '#settings');
  const feminine = page.getByRole('radio', { name: 'Feminine reference', exact: true });
  await press(page, feminine, 'Space');
  const saved = page.locator('.va-settings-profile .va-settings__section-head [role="status"]');
  await expect(saved).toHaveText('Saved');
  const pitch = page.locator('.va-band-editor[data-metric="pitch"]');
  for (const [edge, value] of [
    ['low', GOAL.low],
    ['high', GOAL.high],
  ]) {
    const field = pitch.getByRole('spinbutton', { name: `Pitch band, ${edge} edge` });
    await press(page, field, 'ControlOrMeta+a');
    await page.keyboard.type(String(value));
    await page.keyboard.press('Enter');
    await expect(pitch.getByRole('slider', { name: `Pitch band, ${edge} edge` })).toHaveAttribute(
      'aria-valuenow',
      String(value)
    );
    await expect(pitch.getByRole('status')).toHaveText('Saved');
  }
}

async function pickExercise(page, id) {
  await route(page, '#practice');
  const picker = page.getByRole('combobox', { name: 'Exercise' });
  await expect(picker).toBeEnabled();
  await picker.focus();
  await page.keyboard.press('Shift+Tab');
  await page.keyboard.press('Tab');
  await expect(picker).toBeFocused();
  await picker.selectOption(id);
}

// Records a take of the tone `steps` ([Hz, seconds] repeating) for `seconds` and stops it at the
// recap, which shows no number until the rating or Skip.
//
// Capture holds 640 ms of audio the page has not taken. A machine busy enough to stall the page for
// longer ends the take with "Microphone capture fell behind.", which is the application's answer to
// a starved page. The run then discards that take, which writes nothing, and records it again, up
// to three attempts in all.
async function take(page, mode, steps, seconds = 4) {
  const behind = page.getByRole('alert').filter({ hasText: 'Microphone capture fell behind.' });
  for (let attempt = 1; ; attempt += 1) {
    await page.evaluate((plan) => {
      window.e2eTone = plan;
    }, steps);
    await mode.startTake(page, (control) => press(page, control));
    const stop = button(page, 'Stop');
    const elapsed = page
      .locator('.va-transport__time')
      .filter({ visible: true })
      .first()
      .filter({ hasText: new RegExp(`^0:0[${seconds}-9]$`) });
    await expect(elapsed.or(behind).first()).toBeVisible();
    if (!(await behind.isVisible())) {
      await press(page, stop).catch(async (error) => {
        if (!(await behind.isVisible())) throw error;
      });
      await expect(rating(page).or(behind).first()).toBeVisible();
      if (!(await behind.isVisible())) return;
    }
    expect(attempt, 'capture fell behind on every attempt').toBeLessThan(3);
    test
      .info()
      .annotations.push({ type: 'retake', description: `attempt ${attempt}: capture fell behind` });
    await press(page, button(behind, 'Discard'));
    await press(page, button(page.locator('.va-confirm'), 'Discard the take'));
    await expect(behind).toBeHidden();
  }
}

async function skipRating(page) {
  await press(page, button(recap(page), 'Skip to the numbers'));
  await expect(recap(page).locator('.va-recap__numbers')).toBeVisible();
}

// Rates the take 4 of 5 with the arrow keys and Enter.
async function rateFour(page) {
  const first = rating(page).getByRole('radio', { name: '1 of 5, Far from it', exact: true });
  await press(page, first, 'ArrowRight');
  for (let step = 0; step < 2; step += 1) await page.keyboard.press('ArrowRight');
  await expect(rating(page).getByRole('radio', { name: '4 of 5', exact: true })).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(rating(page).getByRole('radio', { name: '4 of 5', exact: true })).toBeChecked();
  await expect(recap(page).locator('.va-recap__numbers')).toBeVisible();
}

async function discard(page) {
  await press(page, button(actions(page), 'Discard'));
  await press(page, button(page.locator('.va-confirm'), 'Discard the take'));
  await expect(recap(page)).toBeHidden();
}

async function save(page) {
  await press(page, button(actions(page), 'Save and analyze'));
}

// The recap's text with no number from the take: no percentage, cents or next target.
async function expectNeutral(page) {
  const shown = await recap(page).evaluate((node) => {
    const copy = node.cloneNode(true);
    copy.querySelectorAll('[aria-hidden="true"], [hidden]').forEach((hidden) => hidden.remove());
    return copy.textContent;
  });
  expect(shown).not.toMatch(/\d\s?%|cents|\d Hz|starting target/);
}

const cents = (record) => ({
  error_unit: record.error_unit,
  median_offset: Math.abs(record.median_offset) < 5,
  offset_iqr: record.offset_iqr >= 0 && record.offset_iqr < 20,
  scored_seconds: record.scored_seconds >= 3,
});

// The whole loop, from a new profile with no goal chosen.
export async function adaptiveTargetRun(page, mode) {
  const stored = () => mode.stored(page);
  await page.goto(mode.origin);
  await chooseGoal(page);

  // First use: no history, so the anchor is the 180 Hz default and a usable take at 120 Hz offers
  // a starting target near 120 Hz (the tenth of a hertz depends on the capture sample rate: 120.0
  // at 16 kHz, 120.2 at 44.1 kHz, 120.3 at 48 kHz), once the rating is skipped. Keeping the default
  // and discarding the take write nothing.
  await pickExercise(page, 'chant');
  await expect(aside(page)).toContainText('Default anchor (180 Hz)');
  const empty = await stored();
  expect(empty.records).toEqual([]);
  await take(page, mode, [[120, 1]]);
  await expectNeutral(page);
  await expect(
    decision(page).getByRole('button', { name: /^Use .+ as my starting target$/ })
  ).toHaveCount(0);
  await skipRating(page);
  const offeredPitch = /Your pitch sat near (119\.[5-9]|120(?:\.[0-5])?) Hz in this take\./;
  await expect(decision(page)).toContainText(offeredPitch);
  const [, offeredHz] = (await decision(page).textContent()).match(offeredPitch);
  await expect(button(decision(page), `Use ${offeredHz} Hz as my starting target`)).toBeVisible();
  await press(page, button(decision(page), 'Keep the default 180 Hz'));
  await expect(decision(page)).toContainText(
    'Next take: target stays at 180 Hz (you kept the default)'
  );
  await discard(page);
  expect(await stored()).toEqual(empty);

  // A history at 180 Hz: the anchor comes from the recordings.
  await mode.seedHistory(page, historyBackup());
  await pickExercise(page, 'chant');
  await expect(aside(page)).toContainText('Anchor from your recordings (180 Hz)');
  await expect(aside(page)).toContainText(
    "This exercise's target180 Hz ±95 cents, about 170–190 Hz"
  );
  const history = await stored();

  // A qualifying take at 180 Hz proposes 180 · 2^(50/1200) = 185.2744 Hz, shown and saved to a
  // tenth as 185.3 Hz. Before the rating the recap says only that saving can move the target.
  // Discard writes nothing.
  await take(page, mode, [[180, 1]]);
  await expectNeutral(page);
  await expect(decision(page)).toHaveText(/^Saving can move the next take's target\./);
  await rateFour(page);
  await expect(decision(page)).toContainText(
    'Next take: target steps up to 185.3 Hz when you save'
  );
  await discard(page);
  expect(await stored()).toEqual(history);

  // The same take saved: the record carries its cents statistics, the step is written with its
  // context, and the library reloads with the saved anchor.
  await take(page, mode, [[180, 1]]);
  await skipRating(page);
  await expect(decision(page)).toContainText(
    'Next take: target steps up to 185.3 Hz when you save'
  );
  await expect(deltas(page).first()).toHaveText('No earlier pitch reading with these settings.');
  await save(page);
  await expect(aside(page)).toContainText('Saved practice anchor (185.3 Hz)');
  // 185.3 / 2^(95/1200) = 175.4 and 185.3 · 2^(95/1200) = 195.8 Hz.
  await expect(aside(page)).toContainText(
    "This exercise's target185.3 Hz ±95 cents, about 175–196 Hz"
  );
  const stepped = await stored();
  expect(stepped.records).toHaveLength(1);
  const [first] = stepped.records;
  expect(cents(first)).toEqual({
    error_unit: 'cents',
    median_offset: true,
    offset_iqr: true,
    scored_seconds: true,
  });
  expect(first.context.target.anchor_hz).toBe(180);
  const pitch = stepped.preferences.target_overrides.pitch;
  expect({ ...pitch, step_context: JSON.parse(pitch.step_context) }).toEqual({
    low: GOAL.low,
    high: GOAL.high,
    anchor: 185.3,
    step_context: {
      initial_anchor_hz: 180,
      goal_fingerprint: first.context.target.goal_fingerprint,
      goal_low_hz: GOAL.low,
      goal_high_hz: GOAL.high,
      goal_direction: first.context.target.goal_direction,
    },
  });

  // The next take is scored against 185.3 Hz. Three fifths of it at 185.3 Hz and two at 250 Hz
  // (+519 cents) center the median but leave 3 in 5 frames within tolerance: the target holds.
  // Its only earlier take has a different anchor, so nothing is comparable yet.
  await take(
    page,
    mode,
    [
      [185.3, 0.6],
      [250, 0.4],
    ],
    5
  );
  await skipRating(page);
  await expect(decision(page)).toContainText(
    'Next take: target stays at 185.3 Hz; moving it needs 4 in 5 scored frames within ±95 cents'
  );
  await expect(deltas(page).first()).toHaveText('No earlier pitch reading with these settings.');
  await save(page);
  await expect.poll(async () => (await stored()).records.length).toBe(2);
  const held = await stored();
  expect(held.preferences).toEqual(stepped.preferences);
  const second = held.records.find((record) => record.id !== first.id);
  expect(second.context.target.anchor_hz).toBe(185.3);
  expect(second.error_unit).toBe('cents');

  // The step context survives a backup's export and import.
  const imported = await mode.exportAndImport(page);
  expect(imported.target_overrides.pitch).toEqual(pitch);
  await pickExercise(page, 'chant');
  await expect(aside(page)).toContainText('Saved practice anchor (185.3 Hz)');

  // A take held at 185.3 Hz qualifies again (185.3 · 2^(50/1200) = 190.7 Hz); Keep today's target
  // saves it with no step. The one comparable take spent about 3/5 of its time on the target and
  // this one nearly all of it: both medians sit inside the band, and the contour reads more, by the
  // stored records' difference.
  await take(page, mode, [[185.3, 1]]);
  await skipRating(page);
  await expect(decision(page)).toContainText(
    'Next take: target steps up to 190.7 Hz when you save'
  );
  await press(page, button(decision(page), "Keep today's target"));
  await expect(decision(page)).toContainText(
    "Next take: target stays at 185.3 Hz (you kept today's target)"
  );
  const band = await deltas(page).allTextContents();
  await save(page);
  await expect.poll(async () => (await stored()).records.length).toBe(3);
  const kept = await stored();
  expect(kept.preferences).toEqual(stepped.preferences);
  const third = kept.records.find((record) => record.id !== first.id && record.id !== second.id);
  expect(second.percent_in_target).toBeGreaterThan(50);
  expect(second.percent_in_target).toBeLessThan(70);
  expect(third.percent_in_target).toBeGreaterThan(90);
  const hz = (record) => Math.round(record.median_pitch_hz) + ' Hz';
  const contour = Math.round(third.exercise_adherence - second.exercise_adherence);
  expect(band).toEqual([
    `${hz(third)} this time, ${hz(second)} last time.`,
    `${contour} points more on the contour than your last take`,
  ]);

  // Pitch stair at 173.3/185.3/197.3 Hz (the saved anchor and 12 Hz either side) has steps too
  // close for its tolerance, so a flat take is left unscored with that reason.
  await pickExercise(page, 'pitch-stair');
  await take(page, mode, [[185.3, 1]]);
  await skipRating(page);
  await expect(recap(page)).toContainText('On the contour—steps too close to score');
  await discard(page);
  expect((await stored()).records).toHaveLength(3);
}
