// Product checks that need the real acoustic runtime (real Pyodide and Parselmouth). They run
// only with this configuration (`make web-e2e-runtime`), which fails without a runtime; the
// default configuration in the parent directory does not collect them.
import { defineConfig, devices } from '@playwright/test';
import { MUTED } from '../browsers.mjs';

export default defineConfig({
  testDir: '.',
  outputDir: '../../../node_modules/.cache/playwright-runtime-results',
  globalSetup: '../global-setup.mjs',
  metadata: { acousticRuntime: true },
  forbidOnly: Boolean(process.env.CI),
  reporter: process.env.CI ? [['list'], ['github']] : 'list',
  // Loading Pyodide and analyzing in a headless browser takes tens of seconds.
  timeout: 300_000,
  expect: { timeout: 120_000 },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'], launchOptions: MUTED.chromium } },
    { name: 'firefox', use: { ...devices['Desktop Firefox'], launchOptions: MUTED.firefox } },
  ],
});
