// Saved takes use the native recorder's format (realtime/recorder.py): mono
// 16-bit PCM, samples clipped to [-1, 1], scaled by 32767 in float32 and
// rounded half to even, so a take is the same input on both platforms.
const INT16_MAX = 32767;
export const BYTES_PER_SAMPLE = 2;
export const WAV_HEADER_BYTES = 44;

function roundHalfEven(value: number): number {
  const floor = Math.floor(value);
  const fraction = value - floor;
  if (fraction !== 0.5) return Math.round(value);
  return floor % 2 === 0 ? floor : floor + 1;
}

export function pcm16(samples: Float32Array): Int16Array<ArrayBuffer> {
  const out = new Int16Array(samples.length);
  for (let i = 0; i < samples.length; i++)
    out[i] = roundHalfEven(Math.fround(Math.min(1, Math.max(-1, samples[i])) * INT16_MAX));
  return out;
}

export function recordingFile(
  chunks: (ArrayBuffer | Float32Array<ArrayBuffer>)[],
  sampleCount: number,
  sampleRate: number,
  name: string,
  encoding: 'int16' | 'float32' = 'int16'
): File {
  const header = new ArrayBuffer(WAV_HEADER_BYTES);
  const view = new DataView(header);
  const word = (offset: number, value: string) =>
    [...value].forEach((c, i) => view.setUint8(offset + i, c.charCodeAt(0)));
  const width = encoding === 'float32' ? 4 : BYTES_PER_SAMPLE;
  const dataBytes = sampleCount * width;
  word(0, 'RIFF');
  view.setUint32(4, 36 + dataBytes, true);
  word(8, 'WAVE');
  word(12, 'fmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, encoding === 'float32' ? 3 : 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * width, true);
  view.setUint16(32, width, true);
  view.setUint16(34, 8 * width, true);
  word(36, 'data');
  view.setUint32(40, dataBytes, true);
  return new File([header, ...chunks], name, { type: 'audio/wav' });
}
