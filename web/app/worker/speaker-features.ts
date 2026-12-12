import type { VocalCore } from '../../vocal-core/vocal-core';
import { roundLikePython } from '../application/round';
import { spectrum } from './speaker-fft';

const RATE = 16000;
const BINS = 80;
const FFT = 512;

function filters(rate: number) {
  const mel = (hz: number) => Math.log(1 + hz / 700);
  const edges = Array.from(
    { length: BINS + 2 },
    (_, i) => 700 * Math.expm1(mel(20) + ((mel(7600) - mel(20)) * i) / (BINS + 1))
  );
  return Array.from({ length: BINS }, (_, i) => {
    const left = edges[i],
      center = edges[i + 1],
      right = edges[i + 2];
    const weights: number[] = [];
    const start = Math.ceil((left * FFT) / rate);
    for (let k = start; (k * rate) / FFT < right; k++) {
      const hz = (k * rate) / FFT;
      weights.push(Math.min((hz - left) / (center - left), (right - hz) / (right - center)));
    }
    return { start, weights };
  });
}

/** The installed WeSpeaker recipe (engine/neural/features.py), in frame-major order. */
export function speakerFeatures(core: VocalCore, input: Float32Array, sampleRate: number) {
  const rate = Math.min(RATE, sampleRate);
  if (rate <= 15200)
    throw new Error(
      `sample_rate_hz=${rate} must exceed 2·fmax_hz=15200.0 to avoid aliasing the upper filterbank edge`
    );
  const samples = sampleRate > RATE ? core.preprocessSavedAudio(input, sampleRate, true, 0) : input;
  const size = roundLikePython(0.025 * rate, 0),
    hop = roundLikePython(0.01 * rate, 0);
  const frames = 1 + Math.floor((samples.length - size) / hop);
  if (frames < 1)
    throw new Error(
      `Audio is too short to compute speaker embedding (needs at least one ${size}-sample frame).`
    );
  const bank = filters(rate);
  const window = Float64Array.from(
    { length: size },
    (_, i) => (0.5 - 0.5 * Math.cos((2 * Math.PI * i) / (size - 1))) ** 0.85
  );
  const frame = new Float64Array(FFT);
  const totals = new Float64Array(BINS);
  const logs = new Float64Array(frames * BINS);
  for (let f = 0; f < frames; f++) {
    const start = f * hop;
    let mean = 0;
    for (let i = 0; i < size; i++) mean += samples[start + i];
    mean /= size;
    let prior = samples[start] - mean;
    for (let i = 0; i < size; i++) {
      const current = samples[start + i] - mean;
      frame[i] = (current - 0.97 * prior) * window[i];
      prior = current;
    }
    frame.fill(0, size);
    spectrum(frame);
    for (let k = 1; k < FFT / 2; k++) frame[k] = frame[2 * k] ** 2 + frame[2 * k + 1] ** 2;
    for (let b = 0; b < BINS; b++) {
      const filter = bank[b];
      let energy = 0;
      for (let j = 0; j < filter.weights.length; j++)
        energy += frame[filter.start + j] * filter.weights[j];
      const log = Math.log(Math.max(energy, 1e-10));
      logs[f * BINS + b] = log;
      totals[b] += log;
    }
  }
  const features = new Float32Array(logs.length);
  for (let i = 0; i < logs.length; i++) features[i] = logs[i] - totals[i % BINS] / frames;
  return { frames, features };
}
