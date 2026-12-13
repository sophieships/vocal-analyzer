import type { SnapshotSession, VocalCore } from '../../vocal-core/vocal-core';
import type {
  SnapshotCalibrationSummary,
  SnapshotReply,
  SnapshotRequest,
  SnapshotMatchReading,
} from '../application/vowel-snapshot';

interface SnapshotUpdate {
  mode: 'calibrating' | 'tracking';
  calibration_frames: number;
  match: SnapshotMatchReading | null;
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
        const summary = JSON.parse(session.finishCalibration()) as SnapshotCalibrationSummary;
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
      const update = JSON.parse(session.acceptSamples(samples)) as SnapshotUpdate;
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
