// source=web/app/components/evidence-tier.ts
// component=Evidence tier
import figma from 'figma';

const instance = figma.selectedInstance;
const label = instance.getEnum('Tier', {
  'Externally anchored': 'Externally anchored',
  'Continuity-tested': 'Continuity-tested',
  'Descriptive only': 'Descriptive only',
  Experimental: 'Experimental',
  'Externally validated perception': 'Externally validated perception',
});
const tier = label.toLowerCase();

export default {
  id: 'evidence-tier',
  example: figma.code`evidenceTier({ tier: "${tier}", label: "${label}", sentence })`,
};
