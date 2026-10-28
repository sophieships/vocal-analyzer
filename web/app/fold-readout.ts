/*
 * Temporary, for the #1085 iOS Simulator measurement, and removed once its numbers are in HOME.md
 * and STUDIO.md: with ?fold-readout in the URL, a readout fixed in the top-left corner gives the
 * viewport, the safe-area insets and the fold edges of Home and the Studio reading, in CSS px.
 */
import { el } from './shared/dom-helpers';

if (new URLSearchParams(window.location.search).has('fold-readout')) {
  const readout = el('pre', { attrs: { 'aria-hidden': 'true' }, style: 'position:fixed;top:env(safe-area-inset-top);left:0;'
    + 'z-index:2147483647;margin:0;padding:8px 10px;font:600 17px/1.35 ui-monospace,Menlo,monospace;'
    + 'background:rgba(0,0,0,.85);color:#ffe14d;pointer-events:none;white-space:pre' });
  // The insets are read from CSS, the only place env() resolves.
  const insets = el('div', { attrs: { 'aria-hidden': 'true' }, style: 'position:fixed;visibility:hidden;'
    + 'padding-top:env(safe-area-inset-top);padding-bottom:env(safe-area-inset-bottom)' });
  const edge = (selector: string, index: number, side: 'top' | 'bottom') => {
    // An element of another route is in a hidden view and has no boxes.
    const node = document.querySelectorAll(selector)[index];
    return node?.getClientRects().length ? node.getBoundingClientRect()[side].toFixed(1) : '-';
  };
  const update = () => {
    const inset = getComputedStyle(insets);
    readout.textContent = [
      `${window.location.hash || '#'}  scrollY ${window.scrollY.toFixed(1)}`,
      `innerHeight ${window.innerHeight}`,
      `visualViewport.height ${window.visualViewport ? window.visualViewport.height.toFixed(1) : '-'}`,
      `safe-area top ${inset.paddingTop}  bottom ${inset.paddingBottom}`,
      `tab bar top ${edge('body > nav.va-tabbar', 0, 'top')}`,
      `Home Next Start bottom ${edge('#home-view .va-next .va-btn', 0, 'bottom')}`,
      `Home standing 3 bottom ${edge('#home-view .va-standing', 2, 'bottom')}`,
      `Studio hero 3 bottom ${edge('.va-reading .va-band-scale[data-size="hero"]', 2, 'bottom')}`,
    ].join('\n');
  };
  let frame = 0;
  const schedule = () => { if (!frame) frame = requestAnimationFrame(() => { frame = 0; update(); }); };
  document.body.append(readout, insets);
  for (const name of ['resize', 'scroll', 'hashchange']) window.addEventListener(name, schedule);
  window.visualViewport?.addEventListener('resize', schedule);
  // A route draws its content after the hash changes, and fonts and data change the layout later.
  new MutationObserver(records => { if (records.some(record => !readout.contains(record.target))) schedule(); })
    .observe(document.body, { childList: true, subtree: true });
  new ResizeObserver(schedule).observe(document.body);
  update();
}
