/*
 * Page-load-only adapter for the local WebAssembly personal vowel snapshot engine
 * (`rust/crates/vocal-core/src/resonance_snapshot.rs`). Kept beside `realtime-client.ts` so
 * Practice views never import `worker/` directly (web/.dependency-cruiser.cjs).
 */
import type { SnapshotSession } from '../vocal-core/vocal-core';
import { createMachine } from './shared/machine';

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

interface SnapshotUpdate {
  mode: 'idle' | 'calibrating' | 'tracking';
  calibration_frames: number;
  match: SnapshotMatchReading | null;
}

interface VowelSnapshotEngine {
  startCalibration(): void;
  finishCalibration(): SnapshotCalibrationSummary;
  clear(): void;
  feedPcm(samples: Float32Array, sampleRateHz: number): SnapshotUpdate | null;
  isUnavailable(): boolean;
}

type LoaderState =
  | { kind: 'idle'; armed: boolean }
  | { kind: 'loading'; rate: number; armed: boolean }
  | { kind: 'ready'; rate: number; session: SnapshotSession; armed: boolean }
  | { kind: 'failed' };

type LoaderEvent =
  | { type: 'arm' }
  | { type: 'disarm' }
  | { type: 'need_rate'; rate: number }
  | { type: 'loaded'; rate: number; session: SnapshotSession }
  | { type: 'failed' };

type CoreLoader = () => Promise<{ createSnapshotSession(rate: number): SnapshotSession }>;

const defaultLoader: CoreLoader = () => import('./worker/live-core').then((m) => m.liveCore());

export function createVowelSnapshotEngine(
  loadCore: CoreLoader = defaultLoader
): VowelSnapshotEngine {
  const machine = createMachine<LoaderState, LoaderEvent>({
    initial: { kind: 'idle', armed: false },
    step(current, event) {
      if (current.kind === 'failed') return current;
      switch (event.type) {
        case 'arm':
          return { ...current, armed: true };
        case 'disarm':
          return { ...current, armed: false };
        case 'need_rate':
          if (event.rate < 16_000) return current;
          if (current.kind === 'loading' && current.rate === event.rate) return current;
          if (current.kind === 'ready' && current.rate === event.rate) return current;
          return { kind: 'loading', rate: event.rate, armed: current.armed };
        case 'loaded':
          return { kind: 'ready', rate: event.rate, session: event.session, armed: current.armed };
        case 'failed':
          return { kind: 'failed' };
        default: {
          const unhandled: never = event;
          return unhandled;
        }
      }
    },
    scopes(s) {
      if (s.kind === 'loading') return [`load:${s.rate}`];
      if (s.kind === 'ready') return [`session:${s.rate}`];
      return [];
    },
    enter(s, _scope, { signal, dispatch }) {
      if (s.kind === 'loading') {
        void loadCore()
          .then((core) => {
            if (signal.aborted) return;
            const session = core.createSnapshotSession(s.rate);
            if (signal.aborted) {
              session.free();
              return;
            }
            dispatch({ type: 'loaded', rate: s.rate, session });
          })
          .catch(() => dispatch({ type: 'failed' }));
        return;
      }
      if (s.kind === 'ready') {
        if (s.armed) s.session.startCalibration();
        signal.onabort = () => s.session.free();
      }
    },
  });

  return {
    startCalibration() {
      machine.dispatch({ type: 'arm' });
      const s = machine.get();
      if (s.kind === 'ready') s.session.startCalibration();
    },
    finishCalibration() {
      machine.dispatch({ type: 'disarm' });
      const s = machine.get();
      if (s.kind === 'failed') throw new Error('wasm_unavailable');
      if (s.kind !== 'ready') throw new Error('insufficient_voiced_frames');
      return JSON.parse(s.session.finishCalibration()) as SnapshotCalibrationSummary;
    },
    clear() {
      machine.dispatch({ type: 'disarm' });
      const s = machine.get();
      if (s.kind === 'ready') s.session.clear();
    },
    feedPcm(samples, sampleRateHz) {
      const s = machine.get();
      if (s.kind === 'failed') return null;
      if (s.kind !== 'ready' || s.rate !== sampleRateHz) {
        machine.dispatch({ type: 'need_rate', rate: sampleRateHz });
        return null;
      }
      return JSON.parse(s.session.acceptSamples(samples)) as SnapshotUpdate;
    },
    isUnavailable() {
      return machine.get().kind === 'failed';
    },
  };
}
