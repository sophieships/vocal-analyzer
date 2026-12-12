import { ByteReader, pcmLayout, mp3Layout } from './audio-layout';
import { prepareAudio } from './audio-decode';
import { ApplicationError } from './contracts';
import type { Contracts } from './contracts';
import { withoutAudioExtension } from './upload-formats';
import { BYTES_PER_SAMPLE, WAV_HEADER_BYTES, pcm16, recordingFile } from './wav';

// Imports may be longer than a live take. Capture also obeys the backup artifact limit.
export const ANALYSIS_MAX_SECONDS = 1800;
export const LIVE_MAX_SECONDS = 300;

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

class AudioTooLong extends ApplicationError {
  // Keep only the playable prefix while waiting for consent, never the decoded AudioBuffer.
  prefix?: File;
}

function checkLength(
  seconds: number | undefined,
  fits: boolean,
  capacity: number | undefined,
  prefix?: (seconds: number) => File
) {
  if (fits && (!seconds || seconds < ANALYSIS_MAX_SECONDS + CAP_TOLERANCE_SECONDS)) return;
  if (!seconds || !capacity || capacity < 1)
    throw new ApplicationError('INVALID_AUDIO', 'This recording is too large to back up.');
  const max = Math.min(ANALYSIS_MAX_SECONDS, Math.floor(capacity));
  const error = new AudioTooLong(
    'AUDIO_TOO_LONG',
    `This recording is ${durationText(seconds)} long. The browser analyzes up to ${durationText(max)} of audio.`,
    undefined,
    { duration_seconds: seconds, max_seconds: max }
  );
  error.prefix = prefix?.(max);
  throw error;
}

type DecodedAudio = Exclude<Awaited<ReturnType<typeof prepareAudio>>, File>;

function monoWav(file: File, audio: DecodedAudio, seconds?: number) {
  const { sampleRate, extension } = audio;
  const samples =
    seconds === undefined ? audio.samples : audio.samples.subarray(0, seconds * sampleRate);
  // Requantizing a lossless FLAC to recorder PCM changes even 16-bit input.
  const lossless = extension === '.flac';
  // The decoded channel is private. Each two-byte write follows its four-byte
  // read, so packing the prefix in place never overwrites an unread sample.
  const data = lossless
    ? samples
    : pcm16(samples, new Int16Array(samples.buffer, samples.byteOffset, samples.length));
  return recordingFile(
    [data],
    samples.length,
    sampleRate,
    withoutAudioExtension(file.name) + '.wav',
    lossless ? 'float32' : 'int16'
  );
}

/** Check what the backup will store before allocating a converted WAV. */
export async function analyzableFile(file: File, limit: number): Promise<File> {
  const checkWav = (
    frames: number,
    rate: number,
    extension: DecodedAudio['extension'],
    decoded?: DecodedAudio
  ) => {
    const width = extension === '.flac' ? Float32Array.BYTES_PER_ELEMENT : BYTES_PER_SAMPLE;
    const bytes = limit - WAV_HEADER_BYTES;
    const capacity = bytes / (rate * width);
    const seconds = frames / rate;
    // Container timestamps can include encoder padding. Near either limit only
    // decoded samples can tell us whether a cut is necessary.
    if (!decoded && extension !== '.flac') {
      const boundary = Math.min(capacity, ANALYSIS_MAX_SECONDS + CAP_TOLERANCE_SECONDS);
      if (seconds <= boundary + CAP_TOLERANCE_SECONDS) return;
    }
    checkLength(
      seconds,
      frames * width <= bytes,
      capacity,
      decoded ? (max) => monoWav(file, decoded, max) : undefined
    );
  };
  const audio = await prepareAudio(file, checkWav);
  if ('samples' in audio) {
    checkWav(audio.samples.length, audio.sampleRate, audio.extension, audio);
    return monoWav(file, audio);
  }
  const reader = new ByteReader(file);
  const pcm = await pcmLayout(reader);
  const mp3 = pcm ? null : await mp3Layout(reader);
  const seconds = pcm ? pcm.frames / pcm.sampleRate : mp3?.ends.at(-1)?.seconds;
  const capacity =
    file.size <= limit
      ? seconds
      : pcm
        ? (limit - (file.size - pcm.frames * pcm.frameBytes) - 1) /
          (pcm.frameBytes * pcm.sampleRate)
        : mp3?.ends.filter((e) => e.offset <= limit).at(-1)?.seconds;
  checkLength(seconds, file.size <= limit, capacity);
  return file;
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
    const prefix = error instanceof AudioTooLong ? error.prefix : undefined;
    return application.startAnalysis(
      prefix ?? (await firstSeconds(file, maxSeconds)),
      settings,
      file
    );
  }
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
 * Cut WAV, AIFF and MP3 at whole frames with the other chunks and tags kept.
 * For compressed audio accepted after a header check, encode only the requested prefix.
 */
export async function firstSeconds(file: File, seconds: number): Promise<File> {
  const audio = await prepareAudio(file);
  if ('samples' in audio) return monoWav(file, audio, seconds);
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
