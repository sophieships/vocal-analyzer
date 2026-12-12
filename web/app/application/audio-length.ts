import { ByteReader, pcmLayout, mp3Layout } from './audio-layout';
import { ApplicationError } from './contracts';
import type { Contracts } from './contracts';
import { analyzableFile } from './upload-formats';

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

/** Rejects a recording longer than the browser analyzes, before anything is stored. */
export async function checkAnalysisLength(file: Blob, limit: number): Promise<void> {
  const reader = new ByteReader(file);
  const pcm = await pcmLayout(reader);
  const mp3 = pcm ? null : await mp3Layout(reader);
  const seconds = pcm ? pcm.frames / pcm.sampleRate : mp3?.ends.at(-1)?.seconds;
  if (file.size <= limit && (!seconds || seconds < ANALYSIS_MAX_SECONDS + CAP_TOLERANCE_SECONDS))
    return;
  const capacity = pcm
    ? (limit - (file.size - pcm.frames * pcm.frameBytes) - 1) / (pcm.frameBytes * pcm.sampleRate)
    : mp3?.ends.filter((e) => e.offset <= limit).at(-1)?.seconds;
  if (!seconds || !capacity || capacity < 1)
    throw new ApplicationError('INVALID_AUDIO', 'This recording is too large to back up.');
  const max = Math.min(ANALYSIS_MAX_SECONDS, Math.floor(capacity));
  throw new ApplicationError(
    'AUDIO_TOO_LONG',
    `This recording is ${durationText(seconds)} long. The browser analyzes up to ${durationText(max)} of audio.`,
    undefined,
    { duration_seconds: seconds, max_seconds: max }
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
