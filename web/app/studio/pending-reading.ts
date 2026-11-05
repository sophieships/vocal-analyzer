import {application} from '../application/bootstrap';
import {notice, setNoticeProgress} from '../components/notice';
import {statCell} from '../components/stat-cell';
import {jobFailure, stateLabel} from '../job-rows';
import {el} from '../shared/dom-helpers';
import {uploadQueue} from '../upload-queue';
import {jobStepText} from './studio-notices';

/*
 * A Practice take's panel while its analysis runs (LIBRARY.md): in the reading's place, the
 * analysis's progress, then the take's pitch and time in band from its practice record, and
 * "Measuring…" for resonance and expressiveness. When the analysis finishes the reading opens in
 * its place; when it fails, the panel says so and the row offers Try again.
 */

interface PendingReadingHost {
  /** Shows the panel in the reading's place. */
  show(node: HTMLElement): void;
  /** Opens the recording's reading, once its analysis has finished, if its panel still shows. */
  reopen(id: string): void;
}

const MEASURING = 'Measuring…';

// The take's pitch and time in band, worked out live in Practice and kept in its practice record.
async function practiceNumbers(id: string): Promise<HTMLElement[]> {
  const records = await application.listPracticeRecords();
  const record = records.items.find(item => item.session_id === id);
  if (!record) return [];
  const {median_pitch_hz: pitch, percent_in_target: inBand} = record;
  return [
    el('div', {class: 'va-pending__stats', children: [
      statCell({label: 'Pitch', metric: 'pitch', value: pitch == null ? '—' : Math.round(pitch) + ' Hz', caption: 'median of the take'}),
      statCell({label: 'Time in your band', value: inBand == null ? '—' : Math.round(inBand) + ' %', caption: 'of voiced time'}),
    ]}),
    el('p', {class: 'va-caption', text: 'From Practice. The full analysis replaces these when it finishes.'}),
  ];
}

export function pendingReading(host: PendingReadingHost) {
  // The panel on screen and its progress notice; null once its analysis ended or another opened.
  let shown: {id: string; name: string; panel: HTMLElement; progress: HTMLElement} | null = null;

  uploadQueue.subscribe(event => {
    if (!shown || event.type === 'changed' || event.id !== shown.id) return;
    const entry = uploadQueue.jobs.get(shown.id);
    if (event.type === 'progress' && entry) {
      setNoticeProgress(shown.progress, entry.fraction ?? 0, jobStepText(entry.phase ?? 'analyzing'));
    } else if (event.type === 'done') {
      const {id} = shown;
      shown = null;
      host.reopen(id);
    } else if (event.type === 'failed') {
      shown.progress.replaceWith(notice({kind: 'error', title: stateLabel('failed') + ' ' + shown.name,
        caption: jobFailure({code: entry?.code ?? ''}).text}));
      shown = null;
    }
  });

  return {
    /** True when `id` is a Practice take still analyzing, whose panel now stands in for its reading. */
    open(id: string): boolean {
      const entry = uploadQueue.jobs.get(id);
      if (!entry?.adopted || entry.status === 'error') {
        shown = null;
        return false;
      }
      const name = entry.filename;
      const progress = notice({kind: 'progress', title: 'Analyzing ' + name,
        caption: jobStepText(entry.phase ?? 'queued'), fraction: entry.fraction ?? 0});
      const measuring = el('div', {class: 'va-pending__stats', children: [
        statCell({label: 'Resonance', metric: 'resonance', value: MEASURING, caption: 'from the full analysis', placeholder: true}),
        statCell({label: 'Expressiveness', value: MEASURING, caption: 'from the full analysis', placeholder: true}),
      ]});
      const panel = el('section', {class: 'va-pending', attrs: {'aria-label': name}, children: [progress, measuring]});
      shown = {id, name, panel, progress};
      host.show(panel);
      practiceNumbers(id).then(nodes => { measuring.before(...nodes); }, error => {
        console.warn('The Practice take\'s numbers did not load; its panel shows the progress.', error);
      });
      return true;
    },
  };
}
