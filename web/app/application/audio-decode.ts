import type { VocalCore } from '../../vocal-core/vocal-core';
import { audioFormat, ByteReader, pcmLayout, storedFileExtension } from './audio-layout';
import { ApplicationError } from './contracts';

interface Mono {
  decoderHeap?: number;
  samples: Float32Array;
  sampleRate: number;
}
export type AudioInput = Blob | Mono;

const invalid = (message: string) => new ApplicationError('INVALID_AUDIO', message);

// decodeAudioData resamples to the context's rate. Use the encoded rate when
// present, and the Opus playback rate for WebM and untagged voice memos.
async function encodedFormat(file: File, extension: string) {
  if (extension === '.flac') {
    const head = new DataView(await file.slice(0, 42).arrayBuffer());
    if (head.byteLength < 42 || (head.getUint32(4) & 0x7fffffff) !== 34)
      throw invalid('Incomplete FLAC stream header.');
    const stream = head.getUint32(18);
    // STREAMINFO ends this field with a 36-bit sample count per channel. Zero means unknown.
    const frames = (stream & 15) * 2 ** 32 + head.getUint32(22);
    return { rate: stream >>> 12, bits: ((stream >>> 4) & 31) + 1, frames };
  }
  if (extension === '.m4a') {
    const reader = new ByteReader(file);
    // An MP4 audio sample entry stores the rate as a 16.16 fixed-point number.
    const size = Math.min(file.size, 1 << 20);
    for (const offset of new Set([0, file.size - size])) {
      const bytes = (await reader.bytes(offset, size))!;
      const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
      for (let i = 4; i + 32 <= bytes.length; i++)
        if (
          view.getUint32(i) === 0x6d703461 &&
          view.getUint32(i - 4) >= 36 &&
          view.getUint16(i + 28) >= 8000
        ) {
          // HE-AAC can declare only the core rate, before spectral band replication.
          const rate = view.getUint16(i + 28);
          return { rate: rate <= 24000 ? 48000 : rate };
        }
    }
  }
  return { rate: 48000 };
}

// A video track can run longer than its audio. Use the container duration only
// when the browser recognizes an audio-only file with a finite end.
async function audioOnlyDuration(file: File) {
  if (typeof document === 'undefined') return;
  const media = document.createElement('video');
  media.preload = 'metadata';
  const url = URL.createObjectURL(file);
  let timeout: ReturnType<typeof setTimeout> | undefined;
  try {
    return await new Promise<number | undefined>((resolve) => {
      media.onloadedmetadata = () => {
        const { videoWidth, videoHeight, duration } = media;
        resolve(!videoWidth && !videoHeight && Number.isFinite(duration) ? duration : undefined);
      };
      media.onerror = () => resolve(undefined);
      // Some browsers defer preloading. The decoder can still read the file.
      timeout = setTimeout(() => resolve(undefined), 3000);
      media.src = url;
    });
  } finally {
    clearTimeout(timeout);
    media.onloadedmetadata = media.onerror = null;
    media.removeAttribute('src');
    media.load();
    URL.revokeObjectURL(url);
  }
}

type Compressed = '.flac' | '.m4a' | '.webm';
type CheckDuration = (frames: number, rate: number, extension: Compressed) => void;

async function decodeCompressed(file: File, extension: Compressed, checkDuration?: CheckDuration) {
  const { rate, bits, frames } = await encodedFormat(file, extension);
  if (checkDuration && rate) {
    if (extension === '.flac') {
      if (frames) checkDuration(frames, rate, extension);
    } else {
      const seconds = await audioOnlyDuration(file);
      if (seconds && seconds > 0) checkDuration(seconds * rate, rate, extension);
    }
  }
  let audio: AudioBuffer;
  try {
    audio = await new OfflineAudioContext(1, 1, rate).decodeAudioData(await file.arrayBuffer());
  } catch (error) {
    throw new ApplicationError(
      'INVALID_AUDIO',
      `This recording cannot be analyzed. This browser could not read the ${extension} file.`,
      undefined,
      { reason: String(error) }
    );
  }
  // This AudioBuffer is private. Mix into its first channel and transfer that buffer.
  const samples = audio.getChannelData(0);
  const channels = Array.from({ length: audio.numberOfChannels }, (_, i) =>
    audio.getChannelData(i)
  );
  // Some Web Audio decoders map positive int16 FLAC to [0, 1] using 32767.
  // On Praat's grid every sample is an exact multiple of 1/32768.
  const asymmetric =
    bits === 16 &&
    channels.some((channel) => channel.some((x) => x === 1 || !Number.isInteger(x * 32768)));
  for (let i = 0; i < samples.length; i++) {
    let sum = 0;
    for (const channel of channels) {
      const x = channel[i];
      sum += asymmetric && x > 0 ? Math.round(x * 32767) / 32768 : x;
    }
    samples[i] = sum / channels.length;
  }
  return { samples, sampleRate: audio.sampleRate, extension };
}

/** Workers lack Web Audio. PCM and MPEG files can cross as blobs without a full read. */
export async function prepareAudio(file: File, checkDuration?: CheckDuration) {
  const format = await audioFormat(file);
  if (format === '.flac' || format === '.m4a' || format === '.webm')
    return decodeCompressed(file, format, checkDuration);
  if (format === '.wav' || format === '.aiff' || format === '.mp3') return file;
  const dot = file.name.lastIndexOf('.');
  if (dot < 0) throw invalid('Unsupported audio format. The file has no extension.');
  if (/\.(?:wav|aiff?|mp3)$/i.test(file.name)) return file;
  if (/\.(?:m4a|flac|webm)$/i.test(file.name))
    throw invalid(
      `This recording cannot be analyzed. This browser could not read the ${file.name.slice(dot)} file.`
    );
  throw invalid(
    `Unsupported format '${file.name.slice(dot)}'. Supported: .aif, .aiff, .flac, .m4a, .mp3, .wav, .webm`
  );
}

// G.711 expands the sign, segment and quantization bits to signed 16-bit PCM.
function expandLaw(byte: number, law: 'a' | 'mu'): number {
  const code = byte ^ (law === 'a' ? 0x55 : 0xff);
  const segment = (code >> 4) & 7;
  const step = code & 15;
  if (law === 'mu') {
    const magnitude = (((step << 3) + 132) << segment) - 132;
    return code & 128 ? -magnitude : magnitude;
  }
  const magnitude = ((step << 4) + (segment ? 264 : 8)) << Math.max(0, segment - 1);
  return code & 128 ? magnitude : -magnitude;
}

type LoadCore = () => Promise<Pick<VocalCore, 'decodeMp3' | 'memoryBytes'>>;

async function decodeBlob(
  file: Blob,
  name: string,
  loadCore: LoadCore,
  onTrap?: () => void
): Promise<Mono> {
  const reader = new ByteReader(file);
  const failed = () => invalid(`Failed to load '${name}': invalid or unsupported audio data.`);
  const header = await reader.bytes(0, 4);
  if (header && storedFileExtension(header) === '.mp3') {
    try {
      const decoder = await loadCore();
      const mono = decoder.decodeMp3(new Uint8Array(await file.arrayBuffer()));
      if (!mono) throw failed();
      return { ...mono, decoderHeap: decoder.memoryBytes() };
    } catch (error) {
      if (error instanceof WebAssembly.RuntimeError) {
        onTrap?.();
        if (!/memory|allocat/i.test(error.message)) throw failed();
        throw error;
      }
      if (error instanceof RangeError)
        throw new ApplicationError('RESOURCE_EXHAUSTED', 'Recording exceeds browser memory.');
      throw error;
    }
  }
  const layout = await pcmLayout(reader);
  if (!layout) throw failed();
  const {
    sampleRate,
    frames,
    channels,
    frameBytes,
    sampleBits,
    floating,
    law,
    unsigned,
    littleEndian: le,
  } = layout;
  const width = floating ? sampleBits / 8 : Math.ceil(sampleBits / 8);
  if (
    !channels ||
    !Number.isFinite(sampleRate) ||
    frameBytes !== width * channels ||
    !(floating ? [4, 8] : [1, 2, 3, 4]).includes(width)
  )
    throw failed();
  if (!frames) throw invalid('Recording is empty and cannot be analyzed.');
  const samples = new Float32Array(frames);
  const step = Math.max(1, Math.floor((1 << 20) / frameBytes));
  const start = layout.soundChunk.start + layout.dataOffset;
  for (let base = 0; base < frames; base += step) {
    const count = Math.min(step, frames - base);
    const chunk = await reader.bytes(start + base * frameBytes, count * frameBytes);
    if (!chunk) throw failed();
    const view = new DataView(chunk.buffer, chunk.byteOffset, chunk.length);
    let offset = 0;
    for (let i = 0; i < count; i++) {
      let sum = 0;
      for (let c = 0; c < channels; c++, offset += width) {
        if (law) sum += expandLaw(view.getUint8(offset), law) / 32768;
        else if (floating)
          sum += width === 4 ? view.getFloat32(offset, le) : view.getFloat64(offset, le);
        else if (width === 1)
          sum += (unsigned ? view.getUint8(offset) - 128 : view.getInt8(offset)) / 128;
        else if (width === 2) sum += view.getInt16(offset, le) / 32768;
        else if (width === 3)
          sum +=
            (view.getInt16(offset + (le ? 1 : 0), le) * 256 +
              view.getUint8(offset + (le ? 0 : 2))) /
            8388608;
        else sum += view.getInt32(offset, le) / 2147483648;
      }
      samples[base + i] = sum / channels;
    }
  }
  return { samples, sampleRate };
}

/** The worker accepts a PCM or MPEG blob or a transferred mono Web Audio channel. */
export async function decodeAudio(
  input: AudioInput,
  name: string,
  byteLength: number,
  loadCore: LoadCore,
  onTrap?: () => void
): Promise<Mono> {
  if (
    !input ||
    (input instanceof Blob
      ? input.size !== byteLength
      : !(input.samples instanceof Float32Array) ||
        input.samples.byteLength !== byteLength ||
        !Number.isFinite(input.sampleRate) ||
        input.sampleRate <= 0)
  )
    throw new ApplicationError('CONTRACT_INVALID', 'Invalid audio transfer envelope.');
  const mono = input instanceof Blob ? await decodeBlob(input, name, loadCore, onTrap) : input;
  if (!mono.samples.length) throw invalid('Recording is empty and cannot be analyzed.');
  if (!mono.samples.every(Number.isFinite))
    throw invalid('Recording contains non-finite sample values and cannot be analyzed.');
  return mono;
}
