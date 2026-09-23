import { defineConfig, devices } from '@playwright/test';
import { MUTED } from './browsers.mjs';

export default defineConfig({
  testDir: '.',
  // The acoustic runtime tests have their own configuration (runtime/playwright.config.mjs).
  testIgnore: 'runtime/**',
  outputDir: '../../node_modules/.cache/playwright-results',
  globalSetup: './global-setup.mjs',
  forbidOnly: Boolean(process.env.CI),
  reporter: process.env.CI ? [['list'], ['github']] : 'list',
  timeout: 30_000,
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'], launchOptions: MUTED.chromium } },
    { name: 'firefox', use: { ...devices['Desktop Firefox'], launchOptions: MUTED.firefox } },
    { name: 'webkit', use: { ...devices['Desktop Safari'] } },
  ],
});
