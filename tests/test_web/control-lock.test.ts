import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import test from 'node:test';
import { setControlLocked } from '../../web/app/shared/control-lock';

test('a button keeps focus and ignores presses while locked, then accepts them again', async (t) => {
  const { JSDOM } = createRequire(new URL('../web_golden/package.json', import.meta.url))('jsdom');
  const { window } = new JSDOM('<button>Save</button>', { pretendToBeVisual: true });
  t.after(() => window.close());
  const button = window.document.querySelector('button');
  let presses = 0;
  button.addEventListener('click', () => presses++);
  button.focus();
  button.click();

  setControlLocked(button, true);
  await new Promise((resolve) => window.requestAnimationFrame(resolve));
  assert.equal(window.document.activeElement, button);
  assert.equal(button.getAttribute('aria-disabled'), 'true');
  button.click();
  button.dispatchEvent(new window.MouseEvent('click', { bubbles: true, detail: 1 }));
  assert.equal(presses, 1);

  setControlLocked(button, false);
  assert.equal(window.document.activeElement, button);
  button.click();
  assert.equal(presses, 2);
});
