import type { AudioArtifact } from '../application/operations';

// Match down to the quieter clip, reducing both further for peak headroom.
export function matchingGains(buffers: AudioBuffer[]) {
  const levels = buffers.map((buffer) => {
    let energy = 0;
    let peak = 0;
    for (let channel = 0; channel < buffer.numberOfChannels; channel++) {
      for (const sample of buffer.getChannelData(channel)) {
        energy += sample * sample;
        peak = Math.max(peak, Math.abs(sample));
      }
    }
    return { rms: Math.sqrt(energy / (buffer.length * buffer.numberOfChannels)), peak };
  });
  const target = Math.min(...levels.map(({ rms, peak }) => rms * Math.min(1, 0.98 / peak)));
  // Below −55 dBFS, matching to room noise can make the other clip inaudible.
  if (!(target >= 10 ** (-55 / 20))) return null;
  return levels.map(({ rms }) => target / rms);
}

export interface Pair {
  matched: boolean;
  play(index: number, ended: () => void, failed: () => void): void;
  stop(): void;
}

export async function preparePair(clips: AudioArtifact[], signal: AbortSignal): Promise<Pair> {
  let context: AudioContext | undefined;
  try {
    const ctx = new AudioContext();
    context = ctx;
    const buffers = await Promise.all(
      clips.map(async ({ url, blob }) => {
        if (blob) return ctx.decodeAudioData(await blob.arrayBuffer());
        const response = await fetch(url, { signal });
        if (!response.ok) throw new Error('Audio unavailable');
        return ctx.decodeAudioData(await response.arrayBuffer());
      })
    );
    signal.throwIfAborted();
    const gains = matchingGains(buffers);
    if (!gains) throw new Error('No measurable level');
    return {
      matched: true,
      play(index, ended, failed) {
        const source = ctx.createBufferSource();
        const volume = ctx.createGain();
        volume.gain.value = gains[index];
        source.buffer = buffers[index];
        source.connect(volume).connect(ctx.destination);
        source.onended = ended;
        void ctx
          .resume()
          .then(() => {
            if (!signal.aborted) source.start();
          })
          .catch(failed);
      },
      stop: () => void ctx.close(),
    };
  } catch {
    if (context) void context.close();
    signal.throwIfAborted();
    const audio = new Audio();
    return {
      matched: false,
      play(index, ended, failed) {
        audio.onended = ended;
        audio.onerror = failed;
        audio.src = clips[index].url;
        void audio.play().catch(failed);
      },
      stop() {
        audio.pause();
        audio.removeAttribute('src');
      },
    };
  }
}
