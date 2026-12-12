import { applicationMode } from '../application/mode';
import { UPLOAD_ACCEPT, isUploadableAudio } from '../application/upload-formats';
import { application } from '../application/bootstrap';
import { startAnalysisWithinCap } from '../application/audio-length';
import { lengthCapAsk } from '../length-cap-notice';
import { hasOpenSheet, onSheetOpen } from '../components/sheet';
import { confirmRuntimeDownload, RuntimeDownloadSizeError } from '../runtime-consent';
import { uploadQueue } from '../upload-queue';
import type { FailedJob } from '../job-rows';
import { displayName } from '../recordings-format';
import { errorMessage } from '../shared/dom-helpers';
import { collectSettingsObject } from './realtime-config';
import type { studioNotices } from './studio-notices';

/**
 * How files reach Studio's analyzer: Add recording opens the hidden file input, which takes
 * several audio files at once, and a drop anywhere on the page hands its files over, with the
 * drop overlay shown while files are dragged over the page. `open` is Add recording's action,
 * for the other controls that offer it.
 */
function bindFileIntake(parts: {
  button: HTMLElement;
  input: HTMLInputElement;
  overlay: HTMLElement;
  onFiles(this: void, files: File[]): void;
}) {
  const { button, input, overlay, onFiles } = parts;
  input.accept = UPLOAD_ACCEPT;
  input.multiple = true;
  const open = () => {
    if (!hasOpenSheet()) input.click();
  };
  const clearOverlay = () => overlay.classList.remove('active');
  onSheetOpen(clearOverlay);
  button.addEventListener('click', open);
  input.addEventListener('change', () => {
    if (!hasOpenSheet() && input.files?.length) onFiles(Array.from(input.files));
    input.value = '';
  });
  document.addEventListener('dragover', (event) => {
    event.preventDefault();
    overlay.classList.toggle('active', !hasOpenSheet());
  });
  document.addEventListener('dragleave', (event) => {
    if (event.relatedTarget === null) clearOverlay();
  });
  document.addEventListener('drop', (event) => {
    event.preventDefault();
    clearOverlay();
    if (!hasOpenSheet() && event.dataTransfer?.files.length)
      onFiles(Array.from(event.dataTransfer.files));
  });
  return { open };
}

interface IntakeHost {
  parts: { button: HTMLElement; input: HTMLInputElement; overlay: HTMLElement };
  notices: ReturnType<typeof studioNotices>;
  /** True where this page can stop a running analysis. */
  cancellable: boolean;
  shownRoute(): string | null;
  navigate(route: string): void;
  /** Closes the open recording, which an upload replaces. */
  close(): void;
  /** Follows the started job, named `name`, and opens its report when it finishes. */
  follow(jobId: string, name: string): void;
}

/**
 * Recordings' uploads: one audio file opens its report when it finishes; two or more go through the
 * upload queue. Also the question before the analysis runtime downloads, which an
 * upload, a re-run and a retry each ask.
 */
export function studioIntake(host: IntakeHost) {
  const { notices } = host;
  const askAboutLength = lengthCapAsk(notices.place);

  // The first analysis on a device downloads the analysis runtime, so an upload,
  // a re-run or a retry asks first. False when the user declined or the check failed.
  async function runtimeAgreed(
    place = notices.place,
    signal?: AbortSignal,
    waitForPrompt?: () => Promise<void> | undefined
  ) {
    try {
      return await confirmRuntimeDownload(place, signal, waitForPrompt);
    } catch (err) {
      if (signal?.aborted) return false;
      if (err instanceof RuntimeDownloadSizeError) notices.problem(err.message, '');
      else notices.problem("Couldn't check the analyzer", errorMessage(err));
      return false;
    }
  }

  // One audio file opens its report when it finishes. Two or more go through the upload
  // queue: each is a row in the library, and the library shows the
  // batch's summary when the last one finishes. The open report stays open.
  function handleFiles(files: File[]) {
    const uploadable = files.filter(isUploadableAudio);
    if (uploadable.length <= 1) {
      void handleFile(uploadable[0] || files[0]);
      return;
    }
    const skipped = files.length - uploadable.length;
    // A drop on another page opens Studio; a drop on Studio keeps the open reading.
    if (host.shownRoute() !== 'recordings') host.navigate('recordings');
    if (skipped) {
      notices.warn(
        `${skipped} of ${files.length} files skipped`,
        applicationMode === 'browser'
          ? 'Only WAV, MP3, AIFF, M4A, FLAC and WebM files can be analyzed.'
          : 'Only WAV, MP3, AIFF, M4A and FLAC files can be analyzed.'
      );
    }
    void uploadQueue.upload(uploadable, () => runtimeAgreed());
  }

  async function handleFile(file: File) {
    if (!isUploadableAudio(file)) {
      notices.warn(
        (file?.name || 'This file') + ' cannot be analyzed',
        applicationMode === 'browser'
          ? 'Use WAV, MP3, AIFF, M4A, FLAC or WebM.'
          : 'Use WAV, MP3, AIFF, M4A or FLAC.'
      );
      return;
    }

    // A file dropped on another page asks in Studio. Opening Studio keeps the open recording.
    if (host.shownRoute() !== 'recordings') host.navigate('recordings');
    if (!(await runtimeAgreed())) return;

    // An upload replaces the open recording.
    host.close();

    const name = displayName({ filename: file.name });
    notices.follow(name, 'Saving the recording…', { cancellable: false });

    try {
      const data = await startAnalysisWithinCap(
        application,
        file,
        await collectSettingsObject(),
        askAboutLength
      );
      if (!data) {
        notices.done();
        return;
      }
      host.follow(data.job_id, name);
    } catch (err) {
      notices.done();
      notices.problem("Couldn't save " + name, errorMessage(err));
    }
  }

  const { open } = bindFileIntake({ ...host.parts, onFiles: handleFiles });

  return {
    runtimeAgreed,
    /** Add recording's action: opens the file picker. */
    open,
    /** Try again on a batch of failed uploads, through the upload queue. */
    tryAgain(jobs: FailedJob[]) {
      uploadQueue
        .tryAgain(jobs, () => runtimeAgreed())
        .catch((error) => {
          notices.problem("Couldn't try again", errorMessage(error));
        });
    },
  };
}
