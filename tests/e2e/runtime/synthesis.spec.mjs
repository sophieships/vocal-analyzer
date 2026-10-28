// Practice's "Hear the target" sketch, rendered in the worker with klattwerk's wheel from the runtime package.
import { expect, test } from '../fixtures.mjs';
import { agreeToRuntimeDownload, chooseFeminineReference } from '../releases.mjs';

test('Practice plays the target sketch once the runtime download is agreed', async ({ context, page }) => {
  // Requests from the page, its workers and the service worker for the runtime's two largest files.
  const runtimeRequests = [];
  context.on('request', request => {
    const { pathname } = new URL(request.url());
    if (/(pyodide\.asm\.wasm|klattwerk_lite-0\.2\.1-py3-none-any\.whl)$/.test(pathname)) runtimeRequests.push(pathname);
  });
  await page.goto(process.env.E2E_ORIGIN);
  await page.evaluate(() => { location.hash = '#practice'; });
  await chooseFeminineReference(page);

  const vowels = page.getByRole('group', { name: 'Vowel' });
  // The sketch player sits beside the vowel picker in the "Hear the target" block.
  const audio = vowels.locator('xpath=..').locator('audio');
  await expect(vowels).toBeVisible();
  // Opening Practice renders nothing, so nothing of the runtime is downloaded yet.
  await expect(audio).not.toHaveAttribute('src');
  expect(runtimeRequests).toEqual([]);

  await vowels.getByRole('button', { name: 'ee', exact: true }).click();
  await agreeToRuntimeDownload(page, 'hear the target', audio.and(page.locator('[src^="blob:"]')));

  await expect(audio).toHaveAttribute('src', /^blob:/);
  const seconds = await audio.evaluate(element => new Promise((resolve, reject) => {
    element.addEventListener('loadedmetadata', () => resolve(element.duration), { once: true });
    element.addEventListener('error', () => reject(new Error(`audio error ${element.error?.code}`)), { once: true });
    element.load();
  }));
  expect(seconds).toBeGreaterThan(1.4);
  expect(seconds).toBeLessThan(1.6);
  expect(runtimeRequests.some(path => path.endsWith('/synthesis/klattwerk_lite-0.2.1-py3-none-any.whl'))).toBe(true);
});
