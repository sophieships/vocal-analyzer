import { ApplicationError } from './contracts';
import type { Contracts } from './contracts';
import { analyzableFile } from './upload-formats';

/**
 * The longest recording the browser analyzes, in decoded seconds. Analysis memory grows with the
 * audio's duration, not its file size, and the saved analysis in Pyodide is what this limits:
 * live analysis runs as WebAssembly with flat memory (#1520). On an iPhone 13 Pro (6 GB) the
 * saved analysis peaked at 1,666 MB for 120 s and 2,714 MB for 300 s, measured before CPPS was
 * computed in chunks (#581). Chunked CPPS (#737) cut the whole-analysis peak in headless Chromium
 * from 1,181 to 777 MB at 120 s and from 2,492 to 1,048 MB at 300 s, so a 300 s analysis on the
 * iPhone is estimated near 1.2 GB, below the 1.7 GB that the earlier 120 s limit accepted on
 * 4 GB iPhones. #1525 holds the iPhone measurement. Live takes stop at this length (the
 * browser's `liveMaxSeconds`), so every take can be analyzed whole, and longer uploads are
 * refused.
 */
export const ANALYSIS_MAX_SECONDS = 300;

// A file that rounds to the cap is accepted: MP3 encoders add a few frames of padding.
const CAP_TOLERANCE_SECONDS = 0.5;

/** "2 minutes", "7 min 30 s", "45 s". */
export function durationText(seconds: number): string {
  const whole = Math.round(seconds);
  const minutes = Math.floor(whole / 60);
  const rest = whole % 60;
  if (!minutes) return `${rest} s`;
  if (!rest) return minutes === 1 ? '1 minute' : `${minutes} minutes`;
  return `${minutes} min ${rest} s`;
}

/** Why a live take ended at the runtime's `liveMaxSeconds`. */
export function liveLimitMessage(maxSeconds: number): string {
  return `Recording reached the limit of ${durationText(maxSeconds)}.`;
}

/** Rejects a recording longer than the browser analyzes, before anything is stored. */
export async function checkAnalysisLength(file: Blob): Promise<void> {
  const seconds = await audioDurationSeconds(file);
  if (seconds === null || seconds < ANALYSIS_MAX_SECONDS + CAP_TOLERANCE_SECONDS) return;
  throw new ApplicationError(
    'AUDIO_TOO_LONG',
    `This recording is ${durationText(seconds)} long. The browser analyzes up to ${durationText(ANALYSIS_MAX_SECONDS)} of audio.`,
    undefined,
    { duration_seconds: seconds, max_seconds: ANALYSIS_MAX_SECONDS }
  );
}

/**
 * Starts an analysis, and when the recording is longer than the application analyzes, asks
 * whether to analyze its beginning instead, up to the limit the refusal reports
 * (`details.max_seconds`). Resolves null when the person declines.
 */
export async function startAnalysisWithinCap(
  application: {
    startAnalysis(
      file: File,
      settings: Contracts['AnalysisSettings'],
      original?: File
    ): Promise<Contracts['JobAccepted']>;
  },
  file: File,
  settings: Contracts['AnalysisSettings'],
  ask: (message: string, maxSeconds: number) => Promise<boolean>
): Promise<Contracts['JobAccepted'] | null> {
  try {
    return await application.startAnalysis(file, settings);
  } catch (error) {
    if (!(error instanceof ApplicationError) || error.code !== 'AUDIO_TOO_LONG') throw error;
    const maxSeconds = error.details?.max_seconds;
    if (typeof maxSeconds !== 'number') throw error;
    if (
      !(await ask(
        `${error.message} Analyze the first ${durationText(maxSeconds)}? Only that part of the recording is kept.`,
        maxSeconds
      ))
    )
      return null;
    return application.startAnalysis(
      await firstSeconds(await analyzableFile(file), maxSeconds),
      settings,
      file
    );
  }
}

// Reads byte ranges of a Blob through a 1 MiB window, so walking a long MP3 frame by frame
// reads the file once instead of once per frame.
class ByteReader {
  private start = 0;
  private window = new Uint8Array(0);
  constructor(readonly blob: Blob) {}
  get size() {
    return this.blob.size;
  }
  async bytes(offset: number, length: number): Promise<Uint8Array | null> {
    if (offset < 0 || offset + length > this.blob.size) return null;
    if (offset < this.start || offset + length > this.start + this.window.length) {
      this.start = offset;
      this.window = new Uint8Array(
        await this.blob.slice(offset, offset + Math.max(length, 1 << 20)).arrayBuffer()
      );
    }
    return this.window.subarray(offset - this.start, offset - this.start + length);
  }
}

const ascii = (bytes: Uint8Array, start = 0, length = bytes.length - start) =>
  String.fromCharCode(...bytes.subarray(start, start + length));

interface Chunk {
  id: string;
  start: number;
  size: number;
}
// RIFF and IFF files are a header followed by chunks: a 4-byte id, a 4-byte size, then the data,
// padded to an even length. A size that runs past the end (a recorder that never finished
// writing it) is cut to what the file holds.
async function chunks(reader: ByteReader, littleEndian: boolean): Promise<Chunk[]> {
  const found: Chunk[] = [];
  for (let offset = 12; offset + 8 <= reader.size; ) {
    const header = (await reader.bytes(offset, 8))!;
    const declared = new DataView(header.buffer, header.byteOffset, 8).getUint32(4, littleEndian);
    const size = Math.min(declared, reader.size - offset - 8);
    found.push({ id: ascii(header, 0, 4), start: offset + 8, size });
    offset += 8 + size + (size % 2);
  }
  return found;
}

// Where the sample frames are and how long they last, for one uncompressed PCM container.
interface PcmLayout {
  kind: 'wav' | 'aiff';
  chunks: Chunk[];
  sampleRate: number;
  frameBytes: number;
  frames: number;
  /** Byte offset of the first sample frame inside the sound chunk. */
  dataOffset: number;
  soundChunk: Chunk;
  formatChunk: Chunk;
}

async function wavLayout(reader: ByteReader): Promise<PcmLayout | null> {
  const list = await chunks(reader, true);
  const formatChunk = list.find((chunk) => chunk.id === 'fmt ');
  const soundChunk = list.find((chunk) => chunk.id === 'data');
  if (!formatChunk || !soundChunk || formatChunk.size < 16) return null;
  const format = new DataView((await reader.bytes(formatChunk.start, 16))!.slice().buffer);
  const sampleRate = format.getUint32(4, true);
  const frameBytes = format.getUint16(12, true);
  if (!sampleRate || !frameBytes) return null;
  return {
    kind: 'wav',
    chunks: list,
    sampleRate,
    frameBytes,
    frames: Math.floor(soundChunk.size / frameBytes),
    dataOffset: 0,
    soundChunk,
    formatChunk,
  };
}

// AIFF stores the sample rate as an 80-bit IEEE 754 extended float.
function extended(bytes: Uint8Array): number {
  const exponent = (((bytes[0] & 0x7f) << 8) | bytes[1]) - 16383;
  const view = new DataView(bytes.slice().buffer);
  const mantissa = view.getUint32(2) * 2 ** 32 + view.getUint32(6);
  return (bytes[0] & 0x80 ? -1 : 1) * mantissa * 2 ** (exponent - 63);
}

const AIFC_BYTES_PER_SAMPLE: Record<string, number | undefined> = {
  NONE: 0,
  sowt: 0,
  twos: 0,
  'raw ': 0,
  fl32: 4,
  FL32: 4,
  fl64: 8,
  FL64: 8,
};

async function aiffLayout(reader: ByteReader, compressed: boolean): Promise<PcmLayout | null> {
  const list = await chunks(reader, false);
  const formatChunk = list.find((chunk) => chunk.id === 'COMM');
  const soundChunk = list.find((chunk) => chunk.id === 'SSND');
  if (
    !formatChunk ||
    !soundChunk ||
    formatChunk.size < (compressed ? 22 : 18) ||
    soundChunk.size < 8
  )
    return null;
  const comm = (await reader.bytes(formatChunk.start, compressed ? 22 : 18))!;
  const view = new DataView(comm.slice().buffer);
  const channels = view.getUint16(0);
  const sampleBits = view.getUint16(6);
  const sampleRate = extended(comm.subarray(8, 18));
  // Compressed AIFC data has no fixed frame size, so its duration is not read here.
  const fixed = compressed ? AIFC_BYTES_PER_SAMPLE[ascii(comm, 18, 4)] : 0;
  if (fixed === undefined || !channels || !(sampleRate > 0)) return null;
  const frameBytes = channels * (fixed || Math.ceil(sampleBits / 8));
  const dataOffset =
    8 + new DataView((await reader.bytes(soundChunk.start, 4))!.slice().buffer).getUint32(0);
  const frames = Math.min(
    view.getUint32(2),
    Math.floor(Math.max(0, soundChunk.size - dataOffset) / frameBytes)
  );
  return {
    kind: 'aiff',
    chunks: list,
    sampleRate,
    frameBytes,
    frames,
    dataOffset,
    soundChunk,
    formatChunk,
  };
}

async function pcmLayout(reader: ByteReader): Promise<PcmLayout | null> {
  const head = await reader.bytes(0, 12);
  if (!head) return null;
  if (ascii(head, 0, 4) === 'RIFF' && ascii(head, 8, 4) === 'WAVE') return wavLayout(reader);
  if (ascii(head, 0, 4) === 'FORM' && ['AIFF', 'AIFC'].includes(ascii(head, 8, 4)))
    return aiffLayout(reader, ascii(head, 8, 4) === 'AIFC');
  return null;
}

const MP3_BITRATES_KBPS = {
  mpeg1: [
    [],
    [0, 32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448],
    [0, 32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384],
    [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
  ],
  mpeg2: [
    [],
    [0, 32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256],
    [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],
    [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],
  ],
};
const MP3_SAMPLE_RATES = {
  3: [44100, 48000, 32000],
  2: [22050, 24000, 16000],
  0: [11025, 12000, 8000],
} as Record<number, number[]>;

interface Mp3Frame {
  length: number;
  samples: number;
  sampleRate: number;
}
// Reads one MPEG audio frame header. Free-format bitrates, which carry no frame length, are
// not read.
function mp3Frame(header: Uint8Array): Mp3Frame | null {
  if (header[0] !== 0xff || (header[1] & 0xe0) !== 0xe0) return null;
  const version = (header[1] >> 3) & 3;
  const layer = 4 - ((header[1] >> 1) & 3);
  const bitrateIndex = header[2] >> 4;
  const rateIndex = (header[2] >> 2) & 3;
  const padding = (header[2] >> 1) & 1;
  if (version === 1 || layer === 4 || bitrateIndex === 0 || bitrateIndex === 15 || rateIndex === 3)
    return null;
  const mpeg1 = version === 3;
  const bitrate = MP3_BITRATES_KBPS[mpeg1 ? 'mpeg1' : 'mpeg2'][layer][bitrateIndex] * 1000;
  const sampleRate = MP3_SAMPLE_RATES[version][rateIndex];
  if (layer === 1)
    return {
      length: (Math.floor((12 * bitrate) / sampleRate) + padding) * 4,
      samples: 384,
      sampleRate,
    };
  const samples = layer === 3 && !mpeg1 ? 576 : 1152;
  return {
    length: Math.floor(((samples / 8) * bitrate) / sampleRate) + padding,
    samples,
    sampleRate,
  };
}

interface Mp3Layout {
  /** Byte offset of the first audio frame, after any ID3v2 tag and VBR header frame. */
  audioStart: number;
  /** Byte offset where each audio frame ends, and the time at that point. */
  ends: { offset: number; seconds: number }[];
  /** The VBR header frame (Xing, Info or VBRI), whose frame count a cut file no longer matches. */
  vbrHeader: { start: number; end: number } | null;
}

// Frames are walked from the first header followed by another valid header, so a stray sync
// word in tag data is not taken for audio. The walk ends at the first byte that is not a frame
// header (an ID3v1 or APE tag, or trailing data).
async function mp3Layout(reader: ByteReader): Promise<Mp3Layout | null> {
  let offset = 0;
  const head = await reader.bytes(0, 10);
  if (!head) return null;
  if (ascii(head, 0, 3) === 'ID3') {
    offset =
      10 +
      (((head[6] & 0x7f) << 21) |
        ((head[7] & 0x7f) << 14) |
        ((head[8] & 0x7f) << 7) |
        (head[9] & 0x7f)) +
      (head[5] & 0x10 ? 10 : 0);
  }
  const searchEnd = Math.min(reader.size, offset + 65536);
  let first: Mp3Frame | null = null;
  for (; offset + 4 <= searchEnd; offset++) {
    const frame = mp3Frame((await reader.bytes(offset, 4))!);
    const next = frame && (await reader.bytes(offset + frame.length, 4));
    if (frame && next && mp3Frame(next)) {
      first = frame;
      break;
    }
  }
  if (!first) return null;
  let vbrHeader: Mp3Layout['vbrHeader'] = null;
  const firstBytes = await reader.bytes(offset, Math.min(first.length, 64));
  if (firstBytes && ['Xing', 'Info', 'VBRI'].some((tag) => ascii(firstBytes).includes(tag))) {
    vbrHeader = { start: offset, end: offset + first.length };
    offset += first.length;
  }
  const audioStart = offset;
  const ends: Mp3Layout['ends'] = [];
  // Counted in samples: a sum of per-frame seconds drifts from the exact duration.
  let samples = 0;
  for (;;) {
    const header = await reader.bytes(offset, 4);
    const frame = header && mp3Frame(header);
    if (!frame || offset + frame.length > reader.size) break;
    offset += frame.length;
    samples += frame.samples;
    ends.push({ offset, seconds: samples / frame.sampleRate });
  }
  return ends.length ? { audioStart, ends, vbrHeader } : null;
}

/**
 * The decoded duration of a WAV, AIFF or MP3 file, read from its headers without decoding it.
 * Null when the file is not one this can read; the analysis then reports its own error.
 */
export async function audioDurationSeconds(file: Blob): Promise<number | null> {
  const reader = new ByteReader(file);
  const pcm = await pcmLayout(reader);
  if (pcm) return pcm.frames / pcm.sampleRate;
  const mp3 = await mp3Layout(reader);
  return mp3 ? mp3.ends.at(-1)!.seconds : null;
}

function setUint32(bytes: Uint8Array, offset: number, value: number, littleEndian: boolean) {
  new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength).setUint32(
    offset,
    value,
    littleEndian
  );
}

/**
 * The first `seconds` of a WAV, AIFF or MP3 file in the same format, cut without decoding: whole
 * sample frames for WAV and AIFF, whole MPEG frames for MP3. The other chunks and tags are kept.
 */
export async function firstSeconds(file: File, seconds: number): Promise<File> {
  const reader = new ByteReader(file);
  const name = file.name;
  const pcm = await pcmLayout(reader);
  if (pcm) {
    const little = pcm.kind === 'wav';
    const frames = Math.min(pcm.frames, Math.floor(seconds * pcm.sampleRate));
    const soundBytes = pcm.dataOffset + frames * pcm.frameBytes;
    const parts: BlobPart[] = [];
    let total = 4;
    for (const chunk of pcm.chunks) {
      const size = chunk === pcm.soundChunk ? soundBytes : chunk.size;
      const header = (await reader.bytes(chunk.start - 8, 8))!.slice();
      setUint32(header, 4, size, little);
      let body: BlobPart = file.slice(chunk.start, chunk.start + size);
      if (chunk === pcm.formatChunk && pcm.kind === 'aiff') {
        const comm = new Uint8Array(
          await file.slice(chunk.start, chunk.start + size).arrayBuffer()
        );
        setUint32(comm, 2, frames, false);
        body = comm;
      }
      parts.push(header, body);
      if (size % 2) parts.push(new Uint8Array(1));
      total += 8 + size + (size % 2);
    }
    const head = (await reader.bytes(0, 12))!.slice();
    setUint32(head, 4, total, little);
    return new File([head, ...parts], name, { type: file.type });
  }
  const mp3 = await mp3Layout(reader);
  if (!mp3)
    throw new ApplicationError(
      'INVALID_AUDIO',
      'The recording could not be read to cut it to length.'
    );
  const kept =
    mp3.ends.filter((end) => end.seconds <= seconds + 1e-9).at(-1)?.offset ?? mp3.audioStart;
  const prefix = mp3.vbrHeader
    ? [file.slice(0, mp3.vbrHeader.start), file.slice(mp3.vbrHeader.end, kept)]
    : [file.slice(0, kept)];
  return new File(prefix, name, { type: file.type });
}
