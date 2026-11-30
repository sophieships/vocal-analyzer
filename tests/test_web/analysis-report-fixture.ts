import type { ReportProvenance, TimelineData } from '../../web/app/application/generated';
import { applyFixtureOverrides } from './fixture-overrides';

export function makeTimeline<K extends keyof TimelineData>(
  overrides?: Pick<TimelineData, K>
): TimelineData {
  return applyFixtureOverrides<TimelineData>(
    {
      duration: 1,
      pitch_contour: [],
      formant_tracks: [],
      intensity_contour: [],
      waveform_samples: [],
      waveform_sample_rate: 4000,
    },
    overrides
  );
}

export function makeReportProvenance<K extends keyof ReportProvenance>(
  overrides?: Pick<ReportProvenance, K>
): ReportProvenance {
  return applyFixtureOverrides<ReportProvenance>(
    {
      method_versions: {},
      analysis_settings: {},
      input_sha256: null,
      stored_sha256: null,
      runtime: {
        kind: 'browser',
        runtime_id: 'test-runtime',
        runtime_manifest_sha256: 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb',
        application_sha256: 'cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc',
      },
      profile: {
        key: 'feminine_reference',
        target_bands: {},
        target_directions: {},
        overrides: {},
      },
    },
    overrides
  );
}

/** A report with nullable scientific values. */
export const report = {
  analysis: {
    audio_info: {
      duration_seconds: 1,
      sample_rate: 16000,
      num_channels: 1,
      file_path: 'voice.wav',
    },
    pitch: {
      mean: 200,
      median: 200,
      min: 180,
      max: 220,
      std_dev: 10,
      range: 40,
      percentage_voiced: 1,
    },
    formants: {},
    harmonicity: { mean_hnr_db: null },
    spectral_tilt: null,
  },
  timeline: makeTimeline({
    pitch_contour: [[0, null]],
    formant_tracks: [[0, null, null, null]],
  }),
  metrics: [{ key: 'f0', label: 'Pitch', category: 'primary', value: null }],
};
