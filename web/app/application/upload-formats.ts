import { applicationMode } from './mode';
import { prepareAudio } from './audio-decode';
import { pcm16, recordingFile } from './wav';

const DECODED_EXTENSIONS = ['m4a', 'flac', ...(applicationMode === 'browser' ? ['webm'] : [])];
const UPLOAD_EXTENSIONS = ['wav', 'mp3', 'aiff', 'aif', ...DECODED_EXTENSIONS];

/** The `accept` attribute of an upload file input. */
export const UPLOAD_ACCEPT = UPLOAD_EXTENSIONS.map((extension) => '.' + extension).join(',');

const extensionOf = (name: string) =>
  (name.includes('.') ? name.split('.').pop()! : '').toLowerCase();

/** The file name without its audio extension: "harbour reading.wav" reads "harbour reading". */
export function withoutAudioExtension(name: string): string {
  return UPLOAD_EXTENSIONS.includes(extensionOf(name))
    ? name.slice(0, name.lastIndexOf('.'))
    : name;
}

export function isUploadableAudio(file: Pick<File, 'name'>): boolean {
  return UPLOAD_EXTENSIONS.includes(extensionOf(file.name));
}

// Store a playable WAV for formats that cannot be cut directly by firstSeconds.
export async function analyzableFile(file: File): Promise<File> {
  const audio = await prepareAudio(file);
  if (!('samples' in audio)) return file;
  const { samples, sampleRate, extension } = audio;
  // Requantizing a lossless FLAC to recorder PCM changes even 16-bit input.
  const lossless = extension === '.flac';
  return recordingFile(
    [lossless ? samples.slice().buffer : pcm16(samples).buffer],
    samples.length,
    sampleRate,
    withoutAudioExtension(file.name) + '.wav',
    lossless ? 'float32' : 'int16'
  );
}
