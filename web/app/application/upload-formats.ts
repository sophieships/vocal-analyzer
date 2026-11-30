import { ApplicationError } from './contracts';
import { pcm16, recordingFile } from './wav';

// The browser's analysis runtime reads WAV, MP3 and AIFF; these formats are decoded to WAV first.
const DECODED_EXTENSIONS = ['m4a', 'flac'];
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

// decodeAudioData resamples to the context's rate. Phone voice memos record at 48 kHz, and
// analysis resamples to 16 kHz itself.
const DECODE_SAMPLE_RATE = 48000;

/**
 * The recording as the browser's analysis runtime reads it: an M4A or FLAC file decoded with
 * WebAudio into a mono 16-bit WAV with the same name and a `.wav` extension, any other file
 * unchanged.
 */
export async function analyzableFile(file: File): Promise<File> {
  const extension = extensionOf(file.name);
  if (!DECODED_EXTENSIONS.includes(extension)) return file;
  let audio: AudioBuffer;
  try {
    audio = await new OfflineAudioContext(1, 1, DECODE_SAMPLE_RATE).decodeAudioData(
      await file.arrayBuffer()
    );
  } catch (error) {
    throw new ApplicationError(
      'INVALID_AUDIO',
      `This recording cannot be analyzed. This browser could not read the .${extension} file.`,
      undefined,
      { reason: String(error) }
    );
  }
  const mono = new Float32Array(audio.length);
  for (let channel = 0; channel < audio.numberOfChannels; channel++) {
    const samples = audio.getChannelData(channel);
    for (let i = 0; i < mono.length; i++) mono[i] += samples[i] / audio.numberOfChannels;
  }
  return recordingFile(
    [pcm16(mono).buffer],
    mono.length,
    audio.sampleRate,
    file.name.slice(0, -extension.length) + 'wav'
  );
}
