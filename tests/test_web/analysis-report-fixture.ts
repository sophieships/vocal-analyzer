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
  timeline: {
    duration: 1,
    pitch_contour: [[0, null]],
    formant_tracks: [[0, null, null, null]],
    intensity_contour: [],
    waveform_samples: [],
    waveform_sample_rate: 4000,
  },
  metrics: [{ key: 'f0', label: 'Pitch', category: 'primary', value: null }],
};
