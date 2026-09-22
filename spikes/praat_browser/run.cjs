const { chromium } = require('playwright');
const http = require('node:http');
const fs = require('node:fs/promises');
const path = require('node:path');

const [rootArgument, outputArgument, executablePath] = process.argv.slice(2);
if (!rootArgument || !outputArgument || !executablePath) {
  throw new Error('Usage: node run.cjs SITE_DIRECTORY OUTPUT_DIRECTORY CHROME_EXECUTABLE');
}
const root = path.resolve(rootArgument);
const output = path.resolve(outputArgument);

(async () => {
  await fs.mkdir(output, { recursive: true });
  const server = http.createServer(async (request, response) => {
    try {
      const pathname = request.url === '/' ? '/index.html' : request.url;
      if (pathname === '/favicon.ico') { response.writeHead(204); response.end(); return; }
      const filename = path.resolve(root, `.${pathname}`);
      if (!filename.startsWith(`${root}${path.sep}`)) {
        response.writeHead(403); response.end(); return;
      }
      const data = await fs.readFile(filename);
      const types = {
        '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript',
        '.json': 'application/json', '.wasm': 'application/wasm',
      };
      response.setHeader('Content-Type', types[path.extname(filename)] || 'application/octet-stream');
      response.end(data);
    } catch (error) { response.writeHead(404); response.end(String(error)); }
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  let browser;
  try {
    browser = await chromium.launch({ executablePath, headless: true });
    const page = await browser.newPage();
    const network = [];
    page.on('request', request => network.push({ method: request.method(), url: request.url() }));
    page.on('console', message => console.log(message.type(), message.text()));
    await page.goto(`http://127.0.0.1:${server.address().port}`);
    await page.locator('#run').click();
    await page.waitForFunction(() => window.probeResult, null, { timeout: 180000 });
    const result = await page.evaluate(() => window.probeResult);
    result.browser = { version: browser.version(), platform: process.platform, architecture: process.arch };
    await fs.writeFile(path.join(output, 'browser.json'), JSON.stringify(result, null, 2));
    await fs.writeFile(path.join(output, 'network.json'), JSON.stringify(network, null, 2));
    await page.screenshot({ path: path.join(output, 'desktop.png') });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.screenshot({ path: path.join(output, 'mobile-layout.png') });
    console.log(JSON.stringify({ status: result.status, error: result.error, browser: result.browser }));
    if (result.status !== 'complete') process.exitCode = 1;
  } finally {
    if (browser) await browser.close();
    await new Promise(resolve => server.close(resolve));
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
