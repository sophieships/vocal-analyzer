export interface AnalysisFailure {
  code?: string | null;
  has_audio?: boolean;
}

interface JobFailure {
  text: string;
  retryable: boolean;
}

const SAVED = 'The recording is saved, so you can retry the analysis.';
const ENGINE_UNAVAILABLE: JobFailure = {
  text: 'The analyzer could not be downloaded or started. Check the connection, then retry.',
  retryable: true,
};
const FAILURES: Record<string, JobFailure> = {
  CANCELLED: { text: 'Analysis canceled. ' + SAVED, retryable: true },
  INTERRUPTED: { text: 'The analysis was interrupted. ' + SAVED, retryable: true },
  PACKAGE_FAILURE: ENGINE_UNAVAILABLE,
  NETWORK_ERROR: ENGINE_UNAVAILABLE,
  RELEASE_UNAVAILABLE: ENGINE_UNAVAILABLE,
  INVALID_AUDIO: {
    text: 'This recording cannot be analyzed. It may be empty, silent, shorter than one second, or in a format the analyzer cannot read.',
    retryable: false,
  },
  AUDIO_TOO_SHORT: {
    text: 'This recording is too short to analyze. Record at least one second.',
    retryable: false,
  },
  RESOURCE_EXHAUSTED: {
    text: 'This recording needs more memory than the browser allows. Trim it or split it into shorter recordings.',
    retryable: false,
  },
  UNSUPPORTED_BROWSER: {
    text: 'This browser cannot run the analyzer. Use a current version of Chrome, Firefox or Safari.',
    retryable: false,
  },
  RELEASE_INVALID: {
    text: 'This page is out of date. Reload it, then retry the analysis.',
    retryable: false,
  },
  RECORDING_UNREADABLE: {
    text: 'The saved recording could not be read, so it cannot be analyzed.',
    retryable: false,
  },
  DETAILS_UNREADABLE: {
    text: 'The saved details of this recording cannot be read, so it cannot be analyzed. Nothing was deleted.',
    retryable: false,
  },
  STORAGE_QUOTA: {
    text: 'Storage is full. Export recordings, then delete recordings or downloaded models to free space.',
    retryable: false,
  },
  CONNECTION_LOST: {
    text: 'Lost connection to the analyzer. Reload the page to see the result.',
    retryable: false,
  },
};
const FAILED: JobFailure = { text: 'The analysis failed. ' + SAVED, retryable: true };

/** The sentence for a failure code, and whether retrying the same recording can succeed. */
export function jobFailure(error: AnalysisFailure | undefined): JobFailure {
  if (error?.code === 'STORAGE_QUOTA' && error.has_audio)
    return {
      text: 'Storage is full. Your recording is saved. Free up space, then try again.',
      retryable: true,
    };
  return (error?.code ? FAILURES[error.code] : undefined) ?? FAILED;
}
