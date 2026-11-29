// source=web/app/components/live-gauge.ts
// component=Live readout
import figma from 'figma';

const instance = figma.selectedInstance;
const status = instance.getEnum('Status', { In: 'in', Out: 'out' });
const value = status === 'in' ? 192 : 119;
const phrase = status === 'in' ? 'inside your band' : '46 Hz under your band';

export default {
  id: 'live-readout',
  example: figma.html`<div class="va-gauge__readout">
  <span class="lg-number">
    <span class="lg-placeholder" aria-hidden="true">– – –</span>
    <span class="lg-value">${value}</span><span class="lg-unit">Hz</span>
    <span class="lg-overflow" hidden></span>
  </span>
  <span class="va-status-pill" data-status="${status}">${phrase}</span>
</div>`,
};
