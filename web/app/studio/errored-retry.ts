import { errorMessage } from '../shared/dom-helpers';
import { retryFailedJob, uploadQueue } from '../upload-queue';
import { jobProgressText, type studioNotices } from './studio-notices';

/* Try again on a failed job from Studio, through the shared retry path (upload-queue.ts). */

interface RetryHost {
  notices: Pick<ReturnType<typeof studioNotices>, 'follow' | 'done' | 'problem'>;
  library: {
    labelOf(id: string): string | null;
    setErroredBusy(id: string, busy: boolean): void;
    removeErrored(id: string): unknown;
    refresh(): Promise<void>;
  };
  runtimeAgreed(): Promise<boolean>;
  /** Whether this page can stop the analysis it follows. */
  cancellable: boolean;
  /** Follows the retried job, named `name`, as the page's current job. */
  follow(jobId: string, name: string): void;
}

export function erroredRetry(host: RetryHost) {
  const { notices, library } = host;
  return async function retryErroredJob(jobId: string, known = 'the recording') {
    let outcome;
    // A Practice take stays the page's adopted job: its row and panel show the retry.
    const adopted = uploadQueue.isAdopted(jobId);
    const name =
      (adopted ? uploadQueue.jobs.get(jobId)?.filename : null) || library.labelOf(jobId) || known;
    try {
      outcome = await retryFailedJob(
        jobId,
        () => host.runtimeAgreed(),
        () => {
          library.setErroredBusy(jobId, true);
          if (!adopted)
            notices.follow(name, jobProgressText({ phase: 'queued' }), {
              cancellable: host.cancellable,
            });
        }
      );
    } catch (error) {
      notices.done();
      notices.problem("Couldn't try " + name + ' again', errorMessage(error));
      library.setErroredBusy(jobId, false);
      return;
    }
    if (outcome === 'busy' || outcome === 'declined') return;
    library.removeErrored(jobId);
    if (outcome === 'done') {
      notices.done();
      void library.refresh();
      return;
    }
    if (adopted) uploadQueue.adopt(jobId, name);
    else host.follow(jobId, name);
  };
}
