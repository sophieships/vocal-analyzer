// The upgrade rehearsal builds each published browser release from its Git tag and takes minutes,
// so it has its own configuration, and the spec skips itself anywhere else.
import { existsSync } from 'node:fs';
import { chromium, defineConfig } from '@playwright/test';

// A machine that keeps one Chromium for every Playwright version names it here.
const shared = '/opt/pw-browsers/chromium';
const executablePath =
  process.env.VOCAL_ANALYZER_CHROMIUM ||
  (!existsSync(chromium.executablePath()) && existsSync(shared) ? shared : undefined);

export default defineConfig({
  testDir: '.',
  outputDir: '../../../node_modules/.cache/playwright-rehearsal',
  forbidOnly: Boolean(process.env.CI),
  reporter: 'list',
  timeout: 240_000,
  // A retry would hide an upgrade that loses data once in a while.
  retries: 0,
  workers: 1,
  metadata: { executablePath },
});
