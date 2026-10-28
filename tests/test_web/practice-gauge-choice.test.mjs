// A gauge choice by someone with no saved Practice layout is saved: the layout it sends passes the
// browser store's catalog check, which mirrors ui_catalog.validate_layout.
import assert from 'node:assert/strict';
import test from 'node:test';
import { validatePreferencesPatch } from '../../web/app/storage/preferences.ts';
import { boot, plain } from './practice-registry-fixture.mjs';

for (const [choice, fields] of [['pitch', ['f0']], ['resonance', ['formant_dispersion']], ['both', ['f0', 'formant_dispersion']]]) {
  test(`with no saved layout, the ${choice} gauge choice is saved and stays chosen`, async t => {
    const c = await boot(t);
    let prefs = plain(c.bodies.preferences);
    c.M.application.getPreferences = async () => structuredClone(prefs);
    c.M.application.patchPreferences = async body => {
      validatePreferencesPatch(body);
      prefs = { ...prefs, layout: { ...prefs.layout, ...body.layout } };
      return structuredClone(prefs);
    };
    await c.activate();
    // Pitch is already shown; another choice first, so the pitch choice sends a layout too.
    if (choice === 'pitch') await c.click(c.hooks.ui.gaugeButtons.resonance);
    await c.click(c.hooks.ui.gaugeButtons[choice]);
    assert.deepEqual(plain(c.hooks.state.gaugeFields), fields);
    assert.equal(c.hooks.ui.gaugeButtons[choice].getAttribute('aria-pressed'), 'true');
    assert.deepEqual(plain(prefs.layout.practice.map(block => block.type)), ['exercise_select', 'ring', 'target_band', 'trace', 'summary']);
    assert.deepEqual(c.warnings.filter(line => line.includes('gauge choice')), []);
  });
}
