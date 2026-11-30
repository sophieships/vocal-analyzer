import { el } from '../shared/dom-helpers';
import { button } from './button';
import { evidenceEntry, evidenceTier, type EvidenceEntry } from './evidence-tier';
import { openSheet } from './sheet';
import { readMoreLink } from './read-more';

interface ExplainContent {
  /** The metric's key in the evidence catalog, e.g. "f0". */
  key: string;
  name: string;
  /** The metric hue for the dot beside the name; none for a metric outside the three families. */
  hue?: 'pitch' | 'resonance' | 'expressiveness';
  /** Plain words, at most two sentences. */
  explanation: string;
  /** Only where the metric invites a misreading. Names no gender verdict. */
  notIs?: string;
  /** The evidence catalog (catalog.json `evidence`); the sheet reads this metric's entry. */
  evidence: { metrics: readonly EvidenceEntry[] };
  /** Conditions in this recording that lowered confidence; the section shows only when there are any. */
  conditions?: string[];
  /** The user guide's page for the metric. */
  readMore?: string | null;
  setting?: { label: string; onPress(this: void): void };
}

// Explain sheet, in a fixed order: the metric's name with a dot in its hue, the explanation,
// "What it is not", the evidence tier, "In this recording", then Read more and the related
// setting. The tier and its sentence come from the evidence catalog. `explains` is the row it
// explains, which the sheet keeps uncovered (openSheet).
export function openExplainSheet(
  content: ExplainContent,
  opener: HTMLElement,
  explains?: HTMLElement | null
): void {
  const entry = evidenceEntry(content.evidence, content.key);
  const conditions = content.conditions || [];
  const setting = content.setting;
  const links = [
    content.readMore ? readMoreLink(content.readMore, content.name) : null,
    setting ? button({ label: setting.label, kind: 'secondary', onPress: setting.onPress }) : null,
  ].filter((link) => link !== null);
  openSheet({
    label: content.name,
    opener,
    explains,
    className: 'va-explain-sheet',
    content: [
      el('h2', {
        class: 'va-sheet__title',
        children: [
          content.hue
            ? el('span', {
                class: 'va-explain-sheet__dot va-explain-sheet__dot--' + content.hue,
                attrs: { 'aria-hidden': 'true' },
              })
            : null,
          el('span', { text: content.name }),
        ],
      }),
      el('p', { class: 'va-sheet__body', text: content.explanation }),
      content.notIs ? section('What it is not', el('p', { text: content.notIs })) : null,
      entry
        ? evidenceTier({ tier: entry.tier, label: entry.label, sentence: entry.description })
        : null,
      conditions.length
        ? section(
            'In this recording',
            el('ul', { children: conditions.map((text) => el('li', { text })) })
          )
        : null,
      links.length ? el('div', { class: 'va-explain-sheet__links', children: links }) : null,
    ],
  });
}

function section(title: string, body: HTMLElement): HTMLElement {
  return el('section', {
    class: 'va-explain-sheet__section',
    children: [el('h3', { text: title }), body],
  });
}
