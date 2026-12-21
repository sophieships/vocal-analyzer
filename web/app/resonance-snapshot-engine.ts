import type { SnapshotReply, SnapshotRequest } from './application/vowel-snapshot';
import { MAX_PREVIEW_CHUNKS } from './worker/live-capture';

/** Each calibration has its own ordered stream of samples, the lock request and replies. */
export function createVowelSnapshotEngine(
  connect: (signal: AbortSignal, lost: () => void) => MessagePort,
  signal: AbortSignal,
  receive: (reply: SnapshotReply) => void
) {
  const fail = (reason: 'unavailable' | 'restarted') => {
    if (!signal.aborted) receive({ type: 'error', reason });
  };
  let port: MessagePort;
  try {
    port = connect(signal, () => fail('restarted'));
  } catch {
    fail('unavailable');
    return;
  }
  let pending = 0;
  let segment = 0;
  let inGap = false;
  const skipPcm = () => {
    if (inGap) return;
    inGap = true;
    segment++;
    receive({ type: 'gap' });
  };
  const send = (request: SnapshotRequest) => port.postMessage(request);
  signal.onabort = () => {
    send({ type: 'close' });
    port.close();
  };
  port.onmessageerror = () => fail('unavailable');
  port.onmessage = ({ data }: MessageEvent<SnapshotReply>) => {
    if (signal.aborted) return;
    if ('take' in data) pending--;
    // A late match must not repopulate the rolling median after a gap.
    if (data.type === 'match' && data.segment !== segment) return;
    receive(data);
  };
  return {
    skipPcm,
    feedPcm(samples: Float32Array, sampleRate: number, take: string) {
      // Capture still needs the buffer for the recording, so only copy bounded preview audio.
      if (pending >= MAX_PREVIEW_CHUNKS) return skipPcm();
      inGap = false;
      pending++;
      send({ type: 'feed', samples, sampleRate, take, segment });
    },
    finishCalibration: () => send({ type: 'lock' }),
  };
}
