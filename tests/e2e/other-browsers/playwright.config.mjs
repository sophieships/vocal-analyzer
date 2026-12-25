// The ten most important tasks of the browser release in three engines at desktop and phone sizes
// (README.md). The files end in `.e2e.mjs`, so `make web-e2e` leaves them alone.
import { defineConfig, devices } from '@playwright/test';

const { defaultBrowserType: _, ...iphone } = devices['iPhone 15'];
const { defaultBrowserType: __, ...pixel } = devices['Pixel 7'];
// Playwright's Firefox has no mobile emulation: this is a desktop Firefox in a phone-sized window.
const smallFirefox = { ...devices['Desktop Firefox'], viewport: { width: 390, height: 844 } };

export default defineConfig({
  testDir: '.',
  testMatch: '**/*.e2e.mjs',
  outputDir: '../../../node_modules/.cache/other-browsers-results',
  globalSetup: '../global-setup.mjs',
  forbidOnly: Boolean(process.env.CI),
  reporter: 'list',
  timeout: 45_000,
  use: { contextOptions: { reducedMotion: 'reduce' }, timezoneId: 'UTC' },
  projects: [
    { name: 'chromium-desktop', use: { ...devices['Desktop Chrome'] } },
    { name: 'chromium-phone', use: { ...pixel, browserName: 'chromium' } },
    { name: 'firefox-desktop', use: { ...devices['Desktop Firefox'] } },
    { name: 'firefox-phone', use: { ...smallFirefox } },
    { name: 'webkit-desktop', use: { ...devices['Desktop Safari'] } },
    { name: 'webkit-phone', use: { ...iphone, browserName: 'webkit' } },
  ],
});
