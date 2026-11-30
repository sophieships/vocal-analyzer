// The ear goes first (U1-03, #949): from Stop until the take is rated or the rating is skipped,
// nothing on the Practice screen holds a pitch, resonance or percentage number from the take. The
// holders are emptied, not blurred, so neither sight nor assistive technology reaches them; the
// rating or Skip shows the recap's numbers.
import assert from 'node:assert/strict';
import test from 'node:test';
import { drain, boot } from './practice-registry-fixture.mjs';

const NUMBER = /\d\s*(Hz|%|cm)/;
const view = (c) => c.window.document.getElementById('practice-view');
// Every text node in the Practice view that holds a number with a unit.
const numbered = (c) => {
  const walker = c.window.document.createTreeWalker(view(c), c.window.NodeFilter.SHOW_TEXT);
  const found = [];
  while (walker.nextNode())
    if (NUMBER.test(walker.currentNode.data)) found.push(walker.currentNode.data);
  return found;
};
const liveRegions = (c) =>
  [...view(c).querySelectorAll('[aria-live], [role="status"], [role="alert"], [role="log"]')]
    .map((node) => node.textContent)
    .filter((text) => text.trim());

// Both gauges, a band of 150–250 Hz, then ten frames at 190 Hz with a 1200 Hz resonance, painted.
async function takeInBand(c) {
  // The fake server stores the gauge choice.
  c.M.application.patchPreferences = async (body) => ({
    ...structuredClone(c.M.prefs.get()),
    layout: body.layout,
  });
  if (c.hooks.state.gauges.length < 2) await c.chooseMetric('Both');
  assert.equal(c.hooks.state.gauges.length, 2);
  c.hooks.state.target = { low: 150, high: 250 };
  await c.start();
  for (let i = 0; i < 10; i++)
    c.clients.at(-1).cb.onPacket({
      frame: { timestamp_s: i * 0.02, voiced: true, f0_hz: 190, duration_s: 0.02, rms_dbfs: -20 },
      resonance: { formant_dispersion_hz: 1200 },
    });
  await drain();
  c.hooks.renderLive();
}

const pitchTrace = (c) =>
  c.hooks.state.gauges[0].root.querySelector('.lg-trace-line').getAttribute('d');
const recapText = (c) => c.hooks.ui.recapPanel.textContent;

// What stays numbered after Stop is the band and target setup, never a value from the take: the
// pitch gauge's scale, the resonance gauge's scale, and the band line's band.
const SETUP = ['50 Hz to 350 Hz', '400 Hz to 1600 Hz', '150–250 Hz'];

const ACTIONS = {
  rating: (ui) => ui.ratingRadios[3],
  skip: (ui) => ui.skipRatingBtn,
  save: (ui) => ui.saveBtn,
};
for (const action of Object.keys(ACTIONS))
  test(`from Stop until the ${action}, the screen holds no number from the take`, async (t) => {
    const c = await boot(t);
    await c.activate();
    await takeInBand(c);
    const ui = c.hooks.ui;
    assert.match(view(c).textContent, /190/, 'the live gauge showed the pitch before Stop');
    assert.ok(
      liveRegions(c).some((text) => /190 Hz/.test(text)),
      'the gauge announced it'
    );
    // Stop pressed, the server not yet answered; then the recap.
    c.clock.now += 5_000;
    await c.click(ui.transportBtn);
    for (const phase of ['finishing', 'recap']) {
      assert.deepEqual(
        numbered(c).filter((text) => !SETUP.includes(text)),
        [],
        phase
      );
      assert.doesNotMatch(view(c).textContent, /190|1200/, phase);
      for (const text of liveRegions(c))
        assert.doesNotMatch(text, /Hz|%|\d\s*cm/, phase + ': ' + text);
      assert.equal(pitchTrace(c), '', phase);
      if (phase === 'finishing') {
        c.clients.at(-1).cb.onStopped('held-1');
        await drain();
      }
    }
    await c.click(ACTIONS[action](ui));
    if (action === 'save') {
      // Save shows the numbers, then clears the panel: the take lives in the practice log now.
      assert.equal(c.creates.length, 1);
      assert.deepEqual(
        [...c.hooks.state.gauges].map((g) => g.hz.textContent),
        ['', '']
      );
      return;
    }
    const cell = [...c.hooks.ui.summaryStats.querySelectorAll('.va-stat')].find(
      (node) => node.querySelector('.va-stat__label').textContent === 'Time in your band'
    );
    assert.equal(cell.querySelector('.va-stat__value').textContent, '100%');
    assert.match(recapText(c), /190 Hz/);
  });

test('a dropped connection holds the numbers too, and Discard leaves the panel ready for the next take', async (t) => {
  const c = await boot(t);
  await c.activate();
  await takeInBand(c);
  // The server ends the take without a Stop press.
  c.clients.at(-1).cb.onStopped('held-1');
  await drain();
  assert.deepEqual(
    numbered(c).filter((text) => !SETUP.includes(text)),
    []
  );
  await c.discard();
  assert.deepEqual(
    [...c.hooks.state.gauges].map((g) => g.hz.textContent),
    ['', '']
  );
  await takeInBand(c);
  assert.match(view(c).textContent, /190/);
});
