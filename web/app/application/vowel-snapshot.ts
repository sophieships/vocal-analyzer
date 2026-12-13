export interface SnapshotCalibrationSummary {
  frame_count: number;
  f0_min_hz: number;
  f0_max_hz: number;
  glide_semitones: number;
  coverage_below_2500_hz: number;
}

export interface SnapshotMatchReading {
  shift_pct: number | null;
  fit_rms_db: number | null;
  supported_harmonics: number;
  supported_low_harmonics: number;
  confidence: string;
  reason: string | null;
}

export type SnapshotRequest =
  | { type: 'feed'; samples: Float32Array; sampleRate: number; take: string; segment: number }
  | { type: 'lock' }
  | { type: 'close' };

export type SnapshotReply =
  | { type: 'progress'; take: string; frames: number }
  | { type: 'match'; take: string; segment: number; reading: SnapshotMatchReading | null }
  | { type: 'gap' }
  | { type: 'locked'; summary: SnapshotCalibrationSummary }
  | { type: 'error'; reason: 'unavailable' | 'restarted' | 'insufficient' | 'rate_changed' };
