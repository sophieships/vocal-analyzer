import type { SnapshotSession, VocalCore } from '../../vocal-core/vocal-core';
import type {
  SnapshotCalibrationSummary,
  SnapshotReply,
  SnapshotRequest,
  SnapshotMatchReading,
} from '../application/vowel-snapshot';
import { isRecord } from '../application/is-record';

interface SnapshotUpdate {
  mode: 'calibrating' | 'tracking';
  calibration_frames: number;
  match: SnapshotMatchReading | null;
}
const finiteOrNull = (value: unknown) => value === null || Number.isFinite(value);

function isSummary(value: unknown): value is SnapshotCalibrationSummary {
  return (
    isRecord(value) &&
    [
      value.frame_count,
      value.f0_min_hz,
      value.f0_max_hz,
      value.glide_semitones,
      value.coverage_below_2500_hz,
    ].every(Number.isFinite)
  );
}
function isReading(value: unknown): value is SnapshotMatchReading {
  return (
    isRecord(value) &&
    finiteOrNull(value.shift_pct) &&
    finiteOrNull(value.fit_rms_db) &&
    Number.isFinite(value.supported_harmonics) &&
    Number.isFinite(value.supported_low_harmonics) &&
    typeof value.confidence === 'string' &&
    (value.reason === null || typeof value.reason === 'string')
  );
}
function isUpdate(value: unknown): value is SnapshotUpdate {
  return (
    isRecord(value) &&
    (value.mode === 'calibrating' || value.mode === 'tracking') &&
    Number.isFinite(value.calibration_frames) &&
    (value.match === null || isReading(value.match))
  );
}

/** The port queues the first frames until the pinned module is ready. */
export async function attachVowelSnapshot(
  port: MessagePort,
  loading: Promise<Pick<VocalCore, 'createSnapshotSession'>>
) {
  const reply = (response: SnapshotReply) => port.postMessage(response);
  let session: SnapshotSession | undefined;
  let rate: number;
  let previousTake: string;
  let previousSegment: number;
  const close = () => {
    port.onmessage = port.onmessageerror = null;
    port.close();
    session?.free();
  };
  const fail = (reason: Extract<SnapshotReply, { type: 'error' }>['reason']) => {
    reply({ type: 'error', reason });
    close();
  };
  const core = await loading.catch(() => null);
  if (!core) return fail('unavailable');
  port.onmessageerror = () => fail('unavailable');
  port.onmessage = ({ data }: MessageEvent<SnapshotRequest>) => {
    if (data.type === 'close') return close();
    try {
      if (data.type === 'lock') {
        if (!session) return fail('insufficient');
        const summary: unknown = JSON.parse(session.finishCalibration());
        if (!isSummary(summary)) return fail('unavailable');
        reply({ type: 'locked', summary });
        return;
      }
      const { samples, sampleRate, take, segment } = data;
      if (!session) {
        session = core.createSnapshotSession(sampleRate);
        rate = sampleRate;
        session.startCalibration();
      } else if (sampleRate !== rate) return fail('rate_changed');
      else if (take !== previousTake || segment !== previousSegment) session.resetInput();
      previousTake = take;
      previousSegment = segment;
      const update: unknown = JSON.parse(session.acceptSamples(samples));
      if (!isUpdate(update)) return fail('unavailable');
      if (update.mode === 'calibrating')
        reply({ type: 'progress', take, frames: update.calibration_frames });
      else reply({ type: 'match', take, segment, reading: update.match });
    } catch (error) {
      // A trap invalidates the shared live instance. Let the scheduler retire the worker.
      if (error instanceof WebAssembly.RuntimeError) throw error;
      fail(
        error instanceof Error && error.message === 'insufficient_voiced_frames'
          ? 'insufficient'
          : 'unavailable'
      );
    }
  };
}
