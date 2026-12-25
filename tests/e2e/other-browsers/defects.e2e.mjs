// What is wrong outside Chrome today. Each test states the right behavior and marks itself as
// failing just before the check that fails, so a failure before that point still counts as one.
import { expect, speak, test } from './engines.mjs';
import { skipFirstRun } from '../fixtures.mjs';
import { takeLogged } from '../releases.mjs';

const CHROME_ON_IPHONE =
  'Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/150.0.0.0 Mobile/15E148 Safari/604.1';
const MAC_STEP = 'Tap aA at the left of the address bar.';
const now = { timeout: 1000 };

// Practice after Start was pressed and the browser refused the microphone.
async function blockedMicrophone(page) {
  await page.addInitScript(() => {
    MediaDevices.prototype.getUserMedia = async () => {
      throw new DOMException('Permission denied', 'NotAllowedError');
    };
  });
  await page.goto(`${process.env.E2E_ORIGIN}#practice`);
  await page.getByRole('button', { name: 'Start', exact: true }).click();
  const heading = page.getByRole('heading', { name: /^Allow the microphone in / });
  await expect(heading).toBeVisible();
  return heading;
}

test('Safari on a Mac gets steps for a Mac', async ({ page, browserName, isMobile }) => {
  test.skip(browserName !== 'webkit' || isMobile, 'Safari on a Mac');
  await expect(await blockedMicrophone(page)).toHaveText(/Safari/);
  test.fail(true, 'The steps are for an iPhone');
  await expect(page.getByText(MAC_STEP)).toBeHidden(now);
});

test.describe('Chrome on an iPhone', () => {
  test.use({ userAgent: CHROME_ON_IPHONE });

  test('is not called Safari when the microphone is blocked', async ({ page, browserName }) => {
    test.skip(browserName !== 'webkit', 'Every browser here on an iPhone runs WebKit');
    const heading = await blockedMicrophone(page);
    test.fail(true, 'The heading reads "Allow the microphone in Safari"');
    await expect(heading).not.toHaveText(/Safari/, now);
  });
});

// A private window: WebKit's ephemeral profile, which refuses the origin private file system as a
// private window does, and Firefox started in private browsing.
test.describe('in a private window', () => {
  let window;
  test.beforeEach(async ({ playwright, browserName, contextOptions }) => {
    test.skip(browserName === 'chromium', 'Chromium allows the file system in a private window');
    const engine = playwright[browserName];
    const private_ = { 'browser.privatebrowsing.autostart': true };
    window =
      browserName === 'firefox'
        ? await engine.launchPersistentContext('', {
            ...contextOptions,
            firefoxUserPrefs: private_,
          })
        : await (await engine.launch()).newContext(contextOptions);
    await window.addInitScript(skipFirstRun);
    await speak(window, 200);
  });
  test.afterEach(async () => {
    const browser = window?.browser();
    await window?.close();
    await browser?.close();
  });

  test('Start says that private browsing is the reason', async ({ browserName }) => {
    const page = await window.newPage();
    await page.goto(`${process.env.E2E_ORIGIN}#practice`);
    await page.getByRole('button', { name: 'Start', exact: true }).click();
    const caption = page.locator('#practice-view .va-transport__caption');
    await expect(caption).toHaveText(/transient reason|Private browsing/);
    if (browserName === 'webkit')
      test.fail(true, 'It reads "The operation failed for an unknown transient reason"');
    await expect(caption).toContainText('Private browsing', now);
  });

  test('Recordings does not say that recordings are still saved', async () => {
    const page = await window.newPage();
    await page.goto(`${process.env.E2E_ORIGIN}#recordings`);
    await expect(page.getByText("The library didn't load")).toBeVisible();
    test.fail(true, 'It reads "Your recordings are still saved." where none can be');
    await expect(page.getByText('Your recordings are still saved.')).toBeHidden(now);
  });
});

test('the rating chosen with an arrow key keeps its focus ring', async ({
  browserName,
  context,
  page,
}) => {
  await speak(context, 200);
  await page.goto(`${process.env.E2E_ORIGIN}#practice`);
  await page.getByRole('button', { name: 'Start', exact: true }).click();
  await takeLogged(page);
  await page.getByRole('button', { name: 'Stop', exact: true }).click();
  const group = page.getByRole('radiogroup', { name: /^How close did that sound/ });
  // Tab into the group, as a keyboard user does.
  await group.getByRole('radio', { name: '1 of 5, Far from it' }).focus();
  await page.keyboard.press('Shift+Tab');
  await page.keyboard.press('Tab');
  await page.keyboard.press('ArrowRight');
  await expect(group.getByRole('radio', { name: '2 of 5' })).toBeFocused();
  // WebKit stops matching :focus-visible on a radio that an arrow key chose.
  if (browserName === 'webkit') test.fail(true, 'No ring shows which rating has the focus');
  await expect(page.locator('.va-rating__option').nth(1)).toHaveCSS('outline-style', 'solid', now);
});
