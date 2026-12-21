// Reads byte ranges of a Blob through a 1 MiB window, so walking a long MP3 frame by frame
// reads the file once instead of once per frame.
export class ByteReader {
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

/** File extension for a stored file, from its leading bytes; `.bin` when the format is not audio. */
export function storedFileExtension(head: Uint8Array) {
  if (ascii(head, 0, 4) === 'RIFF' && ascii(head, 8, 4) === 'WAVE') return '.wav';
  if (ascii(head, 0, 4) === 'FORM' && ['AIFF', 'AIFC'].includes(ascii(head, 8, 4))) return '.aiff';
  if (ascii(head, 0, 4) === 'OggS') return '.ogg';
  if (ascii(head, 0, 4) === 'fLaC') return '.flac';
  if (head[0] === 0x1a && head[1] === 0x45 && head[2] === 0xdf && head[3] === 0xa3) return '.webm';
  if (ascii(head, 4, 4) === 'ftyp') return '.m4a';
  if (ascii(head, 0, 3) === 'ID3' || (head[0] === 0xff && ((head[1] ?? 0) & 0xe0) === 0xe0))
    return '.mp3';
  return '.bin';
}

export async function audioFormat(file: Blob) {
  return storedFileExtension(new Uint8Array(await file.slice(0, 12).arrayBuffer()));
}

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
  channels: number;
  sampleBits: number;
  floating: boolean;
  law?: 'a' | 'mu';
  unsigned: boolean;
  littleEndian: boolean;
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
  const format = new DataView(
    (await reader.bytes(formatChunk.start, Math.min(40, formatChunk.size)))!.slice().buffer
  );
  const encoding = format.getUint16(0, true);
  const tag =
    encoding === 0xfffe && format.byteLength >= 40 ? format.getUint16(24, true) : encoding;
  if (![1, 3, 6, 7].includes(tag)) return null;
  const sampleBits = format.getUint16(14, true);
  if ((tag === 6 || tag === 7) && sampleBits !== 8) return null;
  const sampleRate = format.getUint32(4, true);
  const frameBytes = format.getUint16(12, true);
  if (!sampleRate || !frameBytes) return null;
  return {
    kind: 'wav',
    channels: format.getUint16(2, true),
    sampleBits,
    floating: tag === 3,
    law: tag === 6 ? 'a' : tag === 7 ? 'mu' : undefined,
    unsigned: sampleBits === 8,
    littleEndian: true,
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
  const codec = compressed ? ascii(comm, 18, 4) : 'NONE';
  const fixed = AIFC_BYTES_PER_SAMPLE[codec];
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
    channels,
    sampleBits,
    floating: !!fixed,
    unsigned: codec === 'raw ',
    littleEndian: codec === 'sowt',
    chunks: list,
    sampleRate,
    frameBytes,
    frames,
    dataOffset,
    soundChunk,
    formatChunk,
  };
}

export async function pcmLayout(reader: ByteReader): Promise<PcmLayout | null> {
  const head = await reader.bytes(0, 12);
  if (!head) return null;
  const format = storedFileExtension(head);
  if (format === '.wav') return wavLayout(reader);
  if (format === '.aiff') return aiffLayout(reader, ascii(head, 8, 4) === 'AIFC');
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
  sampleRate: number;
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
export async function mp3Layout(reader: ByteReader): Promise<Mp3Layout | null> {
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
  return ends.length ? { audioStart, ends, vbrHeader, sampleRate: first.sampleRate } : null;
}
