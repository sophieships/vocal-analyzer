const engines = require('playwright');
const http = require('node:http');
const fs = require('node:fs/promises');
const path = require('node:path');

const [rootArgument, outputArgument, browserArgument] = process.argv.slice(2);
if (!rootArgument || !outputArgument || !browserArgument) {
  throw new Error(
    'Usage: node run.cjs SITE_DIRECTORY OUTPUT_DIRECTORY chromium|firefox|webkit|CHROME_EXECUTABLE'
  );
}
const root = path.resolve(rootArgument);
const output = path.resolve(outputArgument);
const engineName = ['chromium', 'firefox', 'webkit'].includes(browserArgument)
  ? browserArgument
  : 'chromium';
// One engine's whole suite, which takes Chromium and WebKit about 7.5 minutes on the CI
// runner (README, Fixtures); the rest is room for a loaded runner.
const timeout = Number(process.env.PRAAT_PROBE_TIMEOUT_MS || 1800000);
if (!Number.isSafeInteger(timeout) || timeout <= 0)
  throw new Error('PRAAT_PROBE_TIMEOUT_MS must be a positive integer');
// The harness plays no audio; the browsers are muted so no run can use the speakers.
// Playwright's WebKit has no mute option.
const launchOptions = {
  headless: true,
  ...(engineName === 'chromium' ? { args: ['--mute-audio'] } : {}),
  ...(engineName === 'firefox' ? { firefoxUserPrefs: { 'media.volume_scale': '0.0' } } : {}),
};
if (browserArgument !== engineName) launchOptions.executablePath = browserArgument;

(async () => {
  await fs.mkdir(output, { recursive: true });
  const server = http.createServer(async (request, response) => {
    try {
      const pathname = request.url === '/' ? '/index.html' : request.url;
      if (pathname === '/favicon.ico') {
        response.writeHead(204);
        response.end();
        return;
      }
      const filename = path.resolve(root, `.${pathname}`);
      if (!filename.startsWith(`${root}${path.sep}`)) {
        response.writeHead(403);
        response.end();
        return;
      }
      const data = await fs.readFile(filename);
      const types = {
        '.html': 'text/html',
        '.js': 'text/javascript',
        '.mjs': 'text/javascript',
        '.json': 'application/json',
        '.wasm': 'application/wasm',
      };
      response.setHeader(
        'Content-Type',
        types[path.extname(filename)] || 'application/octet-stream'
      );
      response.end(data);
    } catch (error) {
      response.writeHead(404);
      response.end(String(error));
    }
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  let browser;
  try {
    browser = await engines[engineName].launch(launchOptions);
    const page = await browser.newPage();
    const network = [];
    const errors = [];
    page.on('pageerror', (error) => errors.push(String(error)));
    page.on('request', (request) => network.push({ method: request.method(), url: request.url() }));
    page.on('console', (message) => console.log(message.type(), message.text()));
    await page.goto(`http://127.0.0.1:${server.address().port}`);
    await page.locator('#run').click();
    try {
      await page.waitForFunction(() => window.probeResult, null, { timeout });
    } catch (error) {
      await fs.writeFile(
        path.join(output, 'progress.json'),
        JSON.stringify(
          {
            stages: await page.evaluate(() => window.probeProgress),
            pageErrors: errors,
            browserVersion: browser.version(),
            timeout_ms: timeout,
          },
          null,
          2
        )
      );
      await fs.writeFile(path.join(output, 'network.json'), JSON.stringify(network, null, 2));
      throw error;
    }
    const result = await page.evaluate(() => window.probeResult);
    result.browser = {
      engine: engineName,
      version: browser.version(),
      platform: process.platform,
      architecture: process.arch,
      product: engineName === 'webkit' ? 'Playwright WebKit desktop harness' : engineName,
      userAgent: await page.evaluate(() => navigator.userAgent),
      physicalMobileDevice: false,
    };
    result.pageErrors = errors;
    if (errors.length) {
      result.status = 'failed';
      result.error = 'Uncaught page error';
    }
    await fs.writeFile(path.join(output, 'browser.json'), JSON.stringify(result, null, 2));
    await fs.writeFile(path.join(output, 'network.json'), JSON.stringify(network, null, 2));
    await page.screenshot({ path: path.join(output, 'desktop.png') });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.screenshot({ path: path.join(output, 'mobile-layout.png') });
    console.log(
      JSON.stringify({ status: result.status, error: result.error, browser: result.browser })
    );
    if (result.status !== 'complete') process.exitCode = 1;
  } finally {
    if (browser) await browser.close();
    await new Promise((resolve) => server.close(resolve));
  }
})().catch(async (error) => {
  const failed = { status: 'failed', error: String(error), engine: engineName };
  await fs.mkdir(output, { recursive: true });
  await fs.writeFile(path.join(output, 'runner-failure.json'), JSON.stringify(failed, null, 2));
  console.error(error);
  process.exitCode = 1;
});
