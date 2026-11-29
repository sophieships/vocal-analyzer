import { el } from './shared/dom-helpers';
import { dateTimeLabel } from './recordings-format';
import type { MetricDetail } from './benchmark-data';

const METRIC_LABELS: Record<string, string> = {
  'pitch.mean': 'Pitch Mean (Hz)',
  'pitch.median': 'Pitch Median (Hz)',
  'pitch.min': 'Pitch Min (Hz)',
  'pitch.max': 'Pitch Max (Hz)',
  'pitch.std_dev': 'Pitch Std Dev (Hz)',
  'pitch.std_dev_semitones': 'Pitch Std Dev (semitones)',
  'pitch.range': 'Pitch Range (Hz)',
  'pitch.percentage_voiced': 'Voiced %',
  'formants.f1_median': 'F1 Median (Hz)',
  'formants.f2_median': 'F2 Median (Hz)',
  'formants.f3_median': 'F3 Median (Hz)',
  'formants.f4_median': 'F4 Median (Hz)',
  'formants.formant_ceiling_hz': 'Formant Ceiling (Hz)',
  'formants.formant_dispersion_hz': 'Formant Dispersion (Hz)',
  'formants.vtl_cm': 'Vocal Tract Length (cm)',
  'formants.per_vowel.aggregate.f1_median': 'Per-Vowel F1 Median (Hz)',
  'formants.per_vowel.aggregate.f2_median': 'Per-Vowel F2 Median (Hz)',
  'formants.per_vowel.aggregate.f3_median': 'Per-Vowel F3 Median (Hz)',
  'harmonicity.mean_hnr_db': 'HNR Mean (dB)',
  'intensity.mean_db': 'Intensity Mean (dB)',
  'voice_quality.raw_h1_h2_db': 'H1-H2 Raw (dB)',
  'voice_quality.corrected_h1_h2_db': 'H1-H2 Corrected (dB)',
  'voice_quality.h1_a3_db': 'H1-A3 (dB)',
  'voice_quality.cpps_db': 'CPPS (dB)',
  'voice_quality.jitter_local_percent': 'Local Jitter (%)',
  'voice_quality.shimmer_local_percent': 'Local Shimmer (%)',
};

export function metricLabel(key: string) {
  return METRIC_LABELS[key] || key;
}

export function formatTimestamp(ts?: string) {
  if (!ts) return '';
  return dateTimeLabel(ts) ?? ts.substring(0, 19);
}

export function entryLabel(entryId?: string) {
    if (!entryId) return '';
    return entryId
      .replace(/^control-/, 'Control: ')
      .replace(/-/g, ' ');
  }

export function shortBranch(branch?: string) {
    if (!branch) return '';
    return branch.replace(/^(feat|fix|chore|docs|test)\//, '');
  }

export function metricCell(detail?: MetricDetail | null) {
    if (!detail || detail.value === null || detail.value === undefined) {
      return el('td', { text: '—' });
    }
    const val = detail.value.toFixed(1);
    if (detail.status === 'pass') {
      const exp = detail.expected != null ? detail.expected.toFixed(1) : '?';
      return el('td', { children: [
        el('span', { class: 'bench-metric-pass', text: val }),
        el('span', {
          class: 'bench-metric-expected',
          text: 'expected ' + exp + ' (±' + detail.allowed!.toFixed(1) + ')',
        }),
      ] });
    }
    if (detail.status === 'fail') {
      const exp2 = detail.expected != null ? detail.expected.toFixed(1) : '?';
      return el('td', { children: [
        el('span', { class: 'bench-metric-fail', text: val }),
        el('span', {
          class: 'bench-metric-expected',
          text: 'expected ' + exp2
            + (detail.allowed != null ? ' (±' + detail.allowed.toFixed(1) + ')' : '')
            + (detail.delta != null ? ', off by ' + detail.delta.toFixed(1) : ''),
        }),
      ] });
    }
    return el('td', { text: val });
  }
