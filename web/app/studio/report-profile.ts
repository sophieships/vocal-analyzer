import {el} from '../shared/dom-helpers';
import type {AnalysisReport} from '../application/contracts';

type PresentedProfile = NonNullable<AnalysisReport['presented_profile']>;

/** Replaces the provenance line after `anchor` (the headline), naming the current profile the bands come from (ADR 0010); a report without `presented_profile` shows none. */
export function showReportProfile(anchor: HTMLElement, presented: PresentedProfile | null | undefined): void {
  anchor.parentElement?.querySelector('[data-block="report-profile"]')?.remove();
  if (!presented) return;
  anchor.after(el('p', {
    class: 'text-xs text-fog2 mt-2',
    attrs: {'data-block': 'report-profile'},
    text: 'Bands from ' + presented.display_name + ', your current profile.',
  }));
}
