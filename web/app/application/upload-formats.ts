import { applicationMode } from './mode';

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
