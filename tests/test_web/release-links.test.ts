import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import { showReleaseLinks } from '../../web/app/application/release-links';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))('jsdom');

test('the page footer links the runtime source offer and notices', () => {
  const { window } = new JSDOM('<body><footer><span>Vocal Analyzer</span></footer></body>', { url: 'https://example.test/' });
  const footer = window.document.querySelector('footer');
  showReleaseLinks(footer, {
    sourcesUrl: 'https://example.test/sources.html',
    noticesUrl: 'https://example.test/runtime/abc/NOTICES.md',
  });
  const links = [...footer.querySelectorAll('nav a')].map((link: HTMLAnchorElement) => [link.textContent, link.href]);
  assert.deepEqual(links, [
    ['Source code and licenses', 'https://example.test/sources.html'],
    ['Notices', 'https://example.test/runtime/abc/NOTICES.md'],
  ]);
  assert.equal(footer.querySelector('span').textContent, 'Vocal Analyzer');
});
