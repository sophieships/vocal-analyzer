// A gauge choice by someone with no saved Practice layout is saved: the layout it sends passes the
// browser store's catalog check, which mirrors ui_catalog.validate_layout.
import assert from 'node:assert/strict';
import test from 'node:test';
import { validatePreferencesPatch } from '../../web/app/storage/preferences.ts';
import { boot, plain } from './practice-registry-fixture.mjs';

for (const [choice, label, fields] of [
  ['pitch', 'Pitch', ['f0']],
  ['resonance', 'Resonance', ['formant_dispersion']],
  ['both', 'Both', ['f0', 'formant_dispersion']],
]) {
  test(`with no saved layout, the ${choice} gauge choice is saved and stays chosen`, async (t) => {
    const c = await boot(t);
    let prefs = plain(c.bodies.preferences);
    c.M.application.getPreferences = async () => structuredClone(prefs);
    c.M.application.patchPreferences = async (body) => {
      validatePreferencesPatch(body);
      prefs = { ...prefs, layout: { ...prefs.layout, ...body.layout } };
      return structuredClone(prefs);
    };
    await c.activate();
    // Pitch is already shown; another choice first, so the pitch choice sends a layout too.
    if (choice === 'pitch') await c.chooseMetric('Resonance');
    await c.chooseMetric(label);
    assert.deepEqual(plain(c.hooks.state.gaugeFields), fields);
    assert.deepEqual(
      [...c.hooks.ui.gaugeChoice.querySelectorAll('[aria-pressed="true"]')].map(
        (node) => node.textContent
      ),
      [label]
    );
    assert.deepEqual(plain(prefs.layout.practice.map((block) => block.type)), [
      'exercise_select',
      'ring',
      'target_band',
      'trace',
      'summary',
    ]);
    assert.deepEqual(
      c.warnings.filter((line) => line.includes('gauge choice')),
      []
    );
  });
}
