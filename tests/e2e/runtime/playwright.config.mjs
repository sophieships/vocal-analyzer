// Product checks run the real bundled core with an assembled release.
import { defineConfig, devices } from '@playwright/test';
import { MUTED } from '../browsers.mjs';

export default defineConfig({
  testDir: '.',
  outputDir: '../../../node_modules/.cache/playwright-runtime-results',
  globalSetup: '../global-setup.mjs',
  metadata: { acousticRuntime: true },
  forbidOnly: Boolean(process.env.CI),
  reporter: process.env.CI ? [['list'], ['github']] : 'list',
  timeout: 300_000,
  expect: { timeout: 120_000 },
  projects: [
    {
      name: 'webkit',
      testMatch: 'packaged-worker.spec.mjs',
      use: { ...devices['Desktop Safari'] },
    },
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'], launchOptions: MUTED.chromium },
    },
    {
      name: 'firefox',
      use: { ...devices['Desktop Firefox'], launchOptions: MUTED.firefox },
    },
  ],
});
