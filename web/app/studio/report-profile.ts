import {el} from '../shared/dom-helpers';
import type {AnalysisReport} from '../application/contracts';

type PresentedProfile = NonNullable<AnalysisReport['presented_profile']>;

/**
 * The provenance line under a report's headline, naming the profile its bands come from (ADR 0007, point 4).
 * When that profile differs from the current one (another key, or other bands), the line
 * says so and, when `represent` is given, offers to re-present the report against the current profile.
 */
function reportProfileLine(
  presented: PresentedProfile | null | undefined,
  represent: (() => void) | null,
): HTMLElement | null {
  if (!presented) return null;
  const line = el('p', {
    class: 'text-xs text-fog2 mt-2',
    attrs: {'data-block': 'report-profile'},
    text: presented.basis === 'current'
      ? 'Bands from ' + presented.display_name + ', your current profile.'
      : 'Bands from ' + presented.display_name + ', the profile this take was analysed with.',
  });
  if (presented.matches_current) return line;
  line.appendChild(document.createTextNode(' Your current bands, from ' + presented.current_display_name + ', differ.'));
  if (represent) {
    line.appendChild(document.createTextNode(' '));
    line.appendChild(el('button', {
      class: 'underline underline-offset-2',
      text: 'Re-present with current profile',
      attrs: {type: 'button'},
      title: 'Show this report against ' + presented.current_display_name + ' without re-analysing it',
      on: {click: represent},
    }));
  }
  return line;
}

/** Replaces the provenance line after `anchor` (the headline); a report without `presented_profile` shows none. */
export function showReportProfile(
  anchor: HTMLElement,
  presented: PresentedProfile | null | undefined,
  represent: (() => void) | null,
): void {
  anchor.parentElement?.querySelector('[data-block="report-profile"]')?.remove();
  const line = reportProfileLine(presented, represent);
  if (line) anchor.after(line);
}
