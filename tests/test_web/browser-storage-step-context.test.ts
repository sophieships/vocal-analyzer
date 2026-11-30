// A saved practice anchor's step context survives a backup export and import, so a retreat on the
// importing device still returns to the initial anchor.
import assert from 'node:assert/strict';
import test from 'node:test';
import { saved, setup } from './browser-store-fixture';
import { savedInitial } from '../../web/app/practice/adaptive-target';
import type { TakeTarget } from '../../web/app/application/generated';
import { restoreArchive } from '../../web/app/storage/restore';

test('the step context of a saved anchor survives a backup export and import', async () => {
  const source = await setup();
  await saved(source.store);
  const stepContext = JSON.stringify({
    initial_anchor_hz: 150,
    goal_fingerprint: 'goal-a',
    goal_low_hz: 165,
    goal_high_hz: 255,
    goal_direction: 'up',
  });
  const before = await source.store.getPreferences();
  await source.store.patchPreferences(
    {
      target_overrides: {
        pitch: { low: 165, high: 255, anchor: 154.4, step_context: stepContext },
      },
    },
    before.revision
  );
  const target = await setup();
  await restoreArchive(target.store, await source.store.exportArchive());

  const pitch = (await target.store.getPreferences()).value.target_overrides!.pitch!;
  assert.equal(pitch.anchor, 154.4);
  const take: TakeTarget = {
    anchor_hz: 154.4,
    anchor_source: 'saved',
    anchor_source_record_id: null,
    goal_low_hz: 165,
    goal_high_hz: 255,
    goal_direction: 'up',
    goal_fingerprint: 'goal-a',
  };
  assert.equal(savedInitial(pitch.step_context, take), 150);
  source.store.close();
  target.store.close();
});
