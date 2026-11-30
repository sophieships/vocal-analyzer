import { el } from '../shared/dom-helpers';

// The catalog's five tiers, strongest evidence first (Sophie, 2026-10-24 on #899).
const TIER_ORDER = [
  'externally anchored',
  'externally validated perception',
  'continuity-tested',
  'descriptive only',
  'experimental',
];

export interface EvidenceEntry {
  key: string;
  tier: string;
  label: string;
  description: string;
}

/** A metric's entry in an evidence catalog (catalog.json `evidence`, or a result's `evidence_status`). */
export function evidenceEntry(
  evidence: { metrics: readonly EvidenceEntry[] },
  key: string
): EvidenceEntry | undefined {
  return evidence.metrics.find((metric) => metric.key === key);
}

// Evidence tier: a five-step strip with this metric's tier lit, its name and the sentence on
// what that tier buys. It does not read as a score: no "n of 5" and no partial fill.
export function evidenceTier(props: {
  tier: string;
  label: string;
  sentence: string;
}): HTMLElement {
  return el('div', {
    class: 'va-evidence',
    children: [
      el('ol', {
        class: 'va-evidence__strip',
        attrs: { 'aria-hidden': 'true' },
        children: TIER_ORDER.map((tier) => {
          const step = el('li', { class: 'va-evidence__step', attrs: { 'data-tier': tier } });
          if (tier === props.tier) step.setAttribute('data-lit', '');
          return step;
        }),
      }),
      el('p', { class: 'va-evidence__label', text: 'Evidence: ' + props.label }),
      el('p', { class: 'va-evidence__sentence', text: props.sentence }),
    ],
  });
}
