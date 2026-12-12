import { ByteReader, mp3Layout, pcmLayout } from './audio-layout';
import { ApplicationError } from './contracts';

interface Mono {
  samples: Float32Array;
  sampleRate: number;
}
export type AudioInput = Blob | Mono;

const invalid = (message: string) => new ApplicationError('INVALID_AUDIO', message);

// decodeAudioData resamples to the context's rate. Use the encoded rate when
// present, and the Opus playback rate for WebM and untagged voice memos.
async function encodedRate(file: File, extension: string): Promise<number> {
  const reader = new ByteReader(file);
  if (extension === 'mp3') return (await mp3Layout(reader))?.sampleRate ?? 48000;
  if (extension === 'flac') {
    const head = await reader.bytes(0, 22);
    if (head && new DataView(head.buffer).getUint32(0) === 0x664c6143)
      return new DataView(head.buffer).getUint32(18) >>> 12;
  }
  if (extension === 'm4a') {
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
        )
          return view.getUint16(i + 28);
    }
  }
  return 48000;
}

export async function decodeCompressed(file: File): Promise<Mono> {
  const extension = file.name.split('.').at(-1)!.toLowerCase();
  const rate = await encodedRate(file, extension);
  let audio: AudioBuffer;
  try {
    audio = await new OfflineAudioContext(1, 1, rate).decodeAudioData(await file.arrayBuffer());
  } catch (error) {
    throw new ApplicationError(
      'INVALID_AUDIO',
      `This recording cannot be analyzed. This browser could not read the .${extension} file.`,
      undefined,
      { reason: String(error) }
    );
  }
  // This AudioBuffer is private. Mix into its first channel and transfer that buffer.
  const samples = audio.getChannelData(0);
  const channels = Array.from({ length: audio.numberOfChannels }, (_, i) =>
    audio.getChannelData(i)
  );
  for (let i = 0; i < samples.length; i++) {
    let sum = 0;
    for (const channel of channels) sum += channel[i];
    samples[i] = sum / channels.length;
  }
  return { samples, sampleRate: audio.sampleRate };
}

/** Workers lack Web Audio. Immutable PCM files can cross as blobs without a full read. */
export async function prepareAudio(file: File): Promise<AudioInput> {
  if (/\.(?:wav|aiff?)$/i.test(file.name)) return file;
  if (/\.(?:mp3|flac|m4a|webm)$/i.test(file.name)) return decodeCompressed(file);
  throw invalid(
    `Unsupported format '${file.name.slice(file.name.lastIndexOf('.'))}'. Supported: .aif, .aiff, .flac, .m4a, .mp3, .wav, .webm`
  );
}

async function decodePcm(file: Blob, name: string): Promise<Mono> {
  const reader = new ByteReader(file);
  const layout = await pcmLayout(reader);
  const failed = () => invalid(`Failed to load '${name}': invalid or unsupported audio data.`);
  if (!layout) throw failed();
  const {
    sampleRate,
    frames,
    channels,
    frameBytes,
    sampleBits,
    floating,
    unsigned,
    littleEndian: le,
  } = layout;
  const width = sampleBits / 8;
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
        if (floating)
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

/** The worker accepts a PCM blob or a transferred mono Web Audio channel. */
export async function decodeAudio(
  input: AudioInput,
  name: string,
  byteLength: number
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
  const mono = input instanceof Blob ? await decodePcm(input, name) : input;
  if (!mono.samples.length) throw invalid('Recording is empty and cannot be analyzed.');
  if (!mono.samples.every(Number.isFinite))
    throw invalid('Recording contains non-finite sample values and cannot be analyzed.');
  return mono;
}
