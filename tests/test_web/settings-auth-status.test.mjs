import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';

test('Settings stays open when the access-key status request rejects and refreshes it on return', async () => {
  const harness = fileURLToPath(new URL('./settings-harness.cjs', import.meta.url));
  const settings = fileURLToPath(new URL('../../web/app/settings.ts', import.meta.url));
  const { stdout } = await promisify(execFile)(process.execPath, [harness, settings], {
    env: {
      ...process.env,
      NODE_PATH: fileURLToPath(new URL('../web_golden/node_modules', import.meta.url)),
      SCENARIOS_JSON: JSON.stringify({
        retry: {
          phone: true,
          steps: [
            { snap: 'checked' },
            { faults: { auth_status: true } },
            { route: 'practice' },
            { route: 'settings', snap: 'refused' },
            { faults: { auth_status: false } },
            { route: 'practice' },
            { route: 'settings' },
          ],
        },
      }),
    },
  });
  const { retry } = JSON.parse(stdout);
  assert.equal(retry.snaps.checked.summaries['Remote access'], 'This server needs no key.');
  assert.equal(retry.snaps.refused.bodyHidden, false);
  assert.equal(retry.snaps.refused.summaries['Remote access'], 'No access key on this device.');
  assert.equal(retry.summaries['Remote access'], 'This server needs no key.');
});
