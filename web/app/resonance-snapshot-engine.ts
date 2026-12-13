import type { SnapshotReply, SnapshotRequest } from './application/vowel-snapshot';
import { MAX_PREVIEW_CHUNKS } from './worker/live-capture';

/** Each calibration has its own ordered stream of samples, the lock request and replies. */
export function createVowelSnapshotEngine(
  connect: (signal: AbortSignal, lost: () => void) => MessagePort,
  signal: AbortSignal,
  receive: (reply: SnapshotReply) => void
) {
  const lost = () => {
    if (!signal.aborted) receive({ type: 'error', reason: 'unavailable' });
  };
  let port: MessagePort;
  try {
    port = connect(signal, lost);
  } catch {
    lost();
    return;
  }
  let pending = 0;
  const send = (request: SnapshotRequest) => port.postMessage(request);
  signal.onabort = () => {
    send({ type: 'close' });
    port.close();
  };
  port.onmessageerror = lost;
  port.onmessage = ({ data }: MessageEvent<SnapshotReply>) => {
    if (signal.aborted) return;
    if ('take' in data) pending--;
    receive(data);
  };
  return {
    feedPcm(samples: Float32Array, sampleRate: number, take: string) {
      // Capture still needs the buffer for the recording, so only copy bounded preview audio.
      if (pending >= MAX_PREVIEW_CHUNKS) return;
      pending++;
      send({ type: 'feed', samples, sampleRate, take });
    },
    finishCalibration: () => send({ type: 'lock' }),
  };
}
