import type { AnalysisReport } from '../application/contracts';
import { el } from '../shared/dom-helpers';

function change(percent?: number | null) {
  if (percent == null) return 'Within baseline variation';
  return (percent > 0 ? '+' : '') + percent.toFixed(1) + '%';
}

export function passageSummary(report: AnalysisReport): HTMLElement[] {
  const baseline = report.vowel_baseline;
  if (!baseline && !report.reading_vowels) return [];
  const count = baseline?.count ?? 0;
  const messages = {
    unavailable: `No verified vowels available. This reading needs matching speech, a transcript and phone alignment. Baseline stays at ${count} of 3.`,
    set_goal: 'Choose a goal to start your vowel baseline.',
    outside_goal: 'This reading falls outside your current goal.',
    building: `${count} of 3 readings saved for your vowel baseline.`,
    baseline: '3 of 3 readings saved. Your next aligned reading can show a change.',
    no_match:
      'No vowel with the same stress was measured in all three baseline readings and this reading.',
    comparison: `Average across matched vowels · ${change(baseline?.shift_percent)}`,
  };
  const nodes: HTMLElement[] = [
    el('h3', { class: 'va-measures__chart-title', text: 'Your vowel baseline' }),
    el('p', {
      text: baseline ? messages[baseline.status] : 'Open the saved reading to see your baseline.',
    }),
  ];
  if (!baseline?.matched.length) return nodes;
  nodes.push(
    el('p', {
      text: 'F1, F2 and F3 in Hz, from baseline to this reading. Stress digits indicate unstressed (0), primary (1) or secondary (2).',
    })
  );
  nodes.push(
    el('ul', {
      class: 'va-measures__list',
      children: baseline.matched.map((row) =>
        el('li', {
          class: 'va-measure',
          children: [
            el('span', { class: 'va-measure__name', text: row.label }),
            el('span', { class: 'va-measure__value', text: change(row.shift_percent) }),
            el('span', {
              class: 'va-measure__note',
              text: row.baseline_hz.map(Math.round).join(' · '),
            }),
            el('span', {
              class: 'va-measure__detail',
              text: row.current_hz.map(Math.round).join(' · '),
            }),
          ],
        })
      ),
    })
  );
  return nodes;
}
