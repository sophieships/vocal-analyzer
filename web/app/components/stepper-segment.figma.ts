// source=web/app/components/stepper.ts
// component=Stepper/Segment
import figma from 'figma';

const instance = figma.selectedInstance;
const state = instance.getEnum('State', { Done: 'done', Current: 'current', Upcoming: 'upcoming' });
const current = state === 'current' ? ' aria-current="step"' : '';
const description = state === 'current' ? 'current step' : state;

export default {
  id: 'stepper/segment',
  example: figma.code`<li class="va-stepper__step" data-state="${state}"${current}>
  <span class="va-stepper__segment" aria-hidden="true"></span>
  <span class="va-stepper__label">Warmup</span>
  <span class="va-visually-hidden">, ${description}</span>
</li>`,
};
