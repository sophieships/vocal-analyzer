// Shared fixtures for studio_app.mjs: the analysis reports a session carries and
// the library, errored-job and session payloads the fake server answers with.

import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(HERE, '..', '..');
// The smallest AnalysisReport the Session contract accepts, with a short
// stored contour and the pitch reference ranges so the compare overlay has
// something to draw.
export const RESULT = {
  analysis: {
    audio_info: { duration_seconds: 3, sample_rate: 16000, num_channels: 1, file_path: 'take.wav' },
    pitch: {
      mean: 180,
      median: 180,
      min: 160,
      max: 200,
      std_dev: 10,
      range: 40,
      percentage_voiced: 1,
    },
    formants: {},
    harmonicity: { mean_hnr_db: null },
    spectral_tilt: null,
  },
  timeline: {
    duration: 3,
    pitch_contour: [
      [0, 170],
      [1, 240],
      [2, 320],
      [3, 185],
    ],
    formant_tracks: [
      [0, 500, 1500, 2700],
      [1.5, 520, 1520, 2720],
      [3, 540, 1540, 2740],
    ],
    intensity_contour: [],
    waveform_samples: [],
    waveform_sample_rate: 4000,
  },
  // What the server presents for the tracks above: (F3 - F1) / 2 = 1100 Hz on each 1.5 s row.
  resonance_f1_f3: {
    row_estimator: 'timeline_burg_f1_f3_v1',
    series: [
      [0, 1100],
      [1.5, 1100],
      [3, 1100],
    ],
    summary: {
      estimator: 'timeline_burg_f1_f3_median_v1',
      value_hz: 1100,
      support_s: 4.5,
      unavailable_reason: null,
    },
  },
  ranges: {
    pitch: {
      metric_name: 'f0',
      unit: 'Hz',
      masculine: { low: 90, high: 155 },
      androgynous: { low: 140, high: 180 },
      feminine: { low: 165, high: 255 },
    },
  },
};
// RESULT with the DOM golden's metrics (pitch, resonance, quality, spectral
// and detail families), so the report renders headline numbers and bays.
export const FULL_RESULT = {
  ...RESULT,
  metrics: JSON.parse(
    readFileSync(resolve(REPO_ROOT, 'tests/fixtures/web/analyzer_result.json'), 'utf8')
  ).metrics.map(({ classification, ...metric }) =>
    classification == null ? metric : { ...metric, classification }
  ),
};

export function summary(id, timestamp) {
  return {
    id,
    label: null,
    filename: `${id}.wav`,
    timestamp,
    duration_seconds: 30,
    has_audio: false,
    headlines: { f0: 180 },
  };
}

export function erroredJob(id) {
  return {
    id,
    label: null,
    filename: `${id}.wav`,
    timestamp: '2026-06-01T10:00:00Z',
    error: 'Analysis failed',
    has_audio: true,
  };
}

export function sessionPayload(id) {
  return {
    id,
    label: null,
    filename: `${id}.wav`,
    timestamp: '2026-06-01T10:00:00Z',
    has_audio: false,
    result: RESULT,
  };
}
