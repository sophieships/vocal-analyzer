import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { presentReport } from '../../web/app/application/presentation';
import { profileCore } from './browser-application-fixture';

async function check() {
  const core = await profileCore();
  const cases = JSON.parse(readFileSync(0, 'utf8'));
  const answers = [];
  for (const [report, goal_profile, target_overrides, goal_set_at, context] of cases) {
    const stored = structuredClone(report);
    const actual = presentReport(
      report,
      { goal_profile, goal_set_at },
      { target_overrides },
      core,
      context
    );
    answers.push(actual);
    assert.deepEqual(report, stored);
  }
  process.stdout.write(JSON.stringify(answers));
}
void check();
