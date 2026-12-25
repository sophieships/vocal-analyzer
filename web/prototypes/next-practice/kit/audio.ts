import coreUrl from '../../../vocal-core/vocal_core_wasm.wasm?url';
import { loadVocalCore, type VocalCore } from '../../../vocal-core/vocal-core';
import { matchingGains } from '../../../app/practice/listening-audio';

export interface Clip {
  samples: Float32Array;
  rate: number;
}

export interface PitchPoint {
  timeS: number;
  /** Null where the core found no voiced pitch. */
  hz: number | null;
}

let core: Promise<VocalCore> | undefined;
const loadCore = () =>
  (core ??= WebAssembly.compileStreaming(fetch(coreUrl))
    .then((module) => loadVocalCore(module))
    .catch((error: unknown) => {
      // The next call tries again instead of repeating a failed download.
      core = undefined;
      throw error;
    }));

const HOP_S = 0.01;

/** The app's own whole-recording pitch track, with the search range narrowed to this voice as the app does. */
export async function pitchOf(clip: Clip): Promise<PitchPoint[]> {
  const { pitchTrack } = await loadCore();
  const samples = Float64Array.from(clip.samples);
  const decode = (floor: number, ceiling: number): PitchPoint[] => {
    const window = Math.max(0.05, (Math.ceil((2 * clip.rate) / floor) + 4) / clip.rate);
    const track = pitchTrack(samples, clip.rate, floor, ceiling, HOP_S, window);
    const points: PitchPoint[] = [];
    for (let i = 0; i < track.length; i += 2) {
      points.push({ timeS: track[i], hz: track[i + 1] > 0 ? track[i + 1] : null });
    }
    return points;
  };
  const wide = decode(60, 700);
  const voiced = wide.flatMap((point) => point.hz ?? []).sort((x, y) => x - y);
  if (voiced.length < 4) return wide;
  const quarter = (part: number) => voiced[Math.floor((voiced.length - 1) * part)];
  return decode(Math.max(60, 0.75 * quarter(0.25)), Math.min(700, 1.5 * quarter(0.75)));
}

/** Median of the voiced pitch between two times, or null with under 0.3 s of voicing. */
export function medianHz(points: PitchPoint[], fromS = 0, toS = Infinity): number | null {
  const voiced = points
    .filter((point) => point.hz !== null && point.timeS >= fromS && point.timeS < toS)
    .map((point) => point.hz as number)
    .sort((a, b) => a - b);
  if (voiced.length * HOP_S < 0.3) return null;
  return voiced[Math.floor(voiced.length / 2)];
}

export const semitones = (from: number, to: number) => 12 * Math.log2(to / from);

export const durationS = (clip: Clip) => clip.samples.length / clip.rate;

export const cut = (clip: Clip, fromS: number, toS: number): Clip => ({
  rate: clip.rate,
  samples: clip.samples.slice(
    Math.max(0, Math.round(fromS * clip.rate)),
    Math.max(0, Math.round(toS * clip.rate))
  ),
});

let context: AudioContext | undefined;
const audioContext = () => (context ??= new AudioContext());

/** Plays clips one after another at matched loudness. Resolves when they end or stop is called. */
export function play(clips: Clip[], gapS = 0.35): { done: Promise<void>; stop(): void } {
  const ctx = audioContext();
  const buffers = clips.map((clip) => {
    const buffer = ctx.createBuffer(1, Math.max(1, clip.samples.length), clip.rate);
    buffer.copyToChannel(Float32Array.from(clip.samples), 0);
    return buffer;
  });
  const gains = (clips.length > 1 && matchingGains(buffers)) || buffers.map(() => 1);
  let finish: () => void;
  const done = new Promise<void>((resolve) => (finish = resolve));
  const sources: AudioBufferSourceNode[] = [];
  void ctx.resume().then(() => {
    let at = ctx.currentTime + 0.03;
    buffers.forEach((buffer, index) => {
      const source = ctx.createBufferSource();
      const volume = ctx.createGain();
      volume.gain.value = gains[index];
      source.buffer = buffer;
      source.connect(volume).connect(ctx.destination);
      source.start(at);
      at += buffer.duration + gapS;
      sources.push(source);
    });
    const last = sources.at(-1);
    if (last) last.onended = () => finish();
    else finish();
  });
  return {
    done,
    stop() {
      for (const source of sources) source.stop();
      finish();
    },
  };
}

export interface Recorder {
  /** 0 to 1, for an input meter. */
  level(): number;
  /** Seconds since recording began. */
  elapsedS(): number;
  stop(): Promise<Clip>;
}

/** Records the microphone into memory only. Rejects when there is no microphone or permission. */
export async function record(): Promise<Recorder> {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
  });
  const ctx = audioContext();
  await ctx.resume();
  const source = ctx.createMediaStreamSource(stream);
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 1024;
  source.connect(analyser);
  const chunks: Blob[] = [];
  const recorder = new MediaRecorder(stream);
  recorder.ondataavailable = (event) => chunks.push(event.data);
  // Also fires by itself when the microphone is unplugged; what was heard until then is kept.
  const stopped = new Promise<void>((resolve) => {
    recorder.onstop = () => resolve();
  });
  recorder.start(250);
  const startedAt = ctx.currentTime;
  const window = new Float32Array(analyser.fftSize);
  return {
    level() {
      analyser.getFloatTimeDomainData(window);
      let energy = 0;
      for (const sample of window) energy += sample * sample;
      return Math.min(1, Math.sqrt(energy / window.length) * 6);
    },
    elapsedS: () => ctx.currentTime - startedAt,
    async stop() {
      if (recorder.state !== 'inactive') recorder.stop();
      await stopped;
      for (const track of stream.getTracks()) track.stop();
      source.disconnect();
      const bytes = await new Blob(chunks, { type: recorder.mimeType }).arrayBuffer();
      const decoded = await ctx.decodeAudioData(bytes);
      return { samples: decoded.getChannelData(0).slice(), rate: decoded.sampleRate };
    },
  };
}

/** A made-up, speech-like voice for the example data: buzz through three resonances, in phrases. */
export function exampleVoice(options: {
  hz: number;
  seconds: number;
  /** How far the melody moves around hz, in semitones. */
  melody?: number;
  /** Semitones the voice drifts by the end; negative falls. */
  drift?: number;
  seed?: number;
}): Clip {
  const rate = 16000;
  const samples = new Float32Array(Math.round(options.seconds * rate));
  let seed = (options.seed ?? 1) * 48271;
  const random = () => (seed = (seed * 48271) % 2147483647) / 2147483647;
  const vowels = [
    [700, 1250, 2700],
    [350, 2200, 2950],
    [480, 1050, 2550],
    [560, 1850, 2650],
  ];
  const state = [0, 0, 0].map(() => [0, 0]);
  let phase = 0;
  let at = 0;
  while (at < samples.length) {
    const syllable = Math.round((0.13 + random() * 0.12) * rate);
    const vowel = vowels[Math.floor(random() * vowels.length)];
    const pause =
      random() < 0.16 ? Math.round((0.16 + random() * 0.22) * rate) : Math.round(0.02 * rate);
    const lift = (random() - 0.5) * (options.melody ?? 4);
    for (let i = 0; i < syllable && at + i < samples.length; i++) {
      const progress = (at + i) / samples.length;
      const hz =
        options.hz *
        2 ** ((lift * Math.sin((Math.PI * i) / syllable) + (options.drift ?? 0) * progress) / 12);
      phase += hz / rate;
      const pulse = phase >= 1 ? 1 : 0;
      phase -= pulse;
      let sample = pulse + (random() - 0.5) * 0.015;
      vowel.forEach((formant, index) => {
        const r = Math.exp((-Math.PI * (70 + index * 40)) / rate);
        const [y1, y2] = state[index];
        const y =
          sample * (1 - r) + 2 * r * Math.cos((2 * Math.PI * formant) / rate) * y1 - r * r * y2;
        state[index] = [y, y1];
        sample = y;
      });
      samples[at + i] = sample * Math.min(1, i / 240, (syllable - i) / 400);
    }
    at += syllable + pause;
  }
  let peak = 0;
  for (const sample of samples) peak = Math.max(peak, Math.abs(sample));
  for (let i = 0; i < samples.length; i++) samples[i] *= 0.3 / (peak || 1);
  return { samples, rate };
}
