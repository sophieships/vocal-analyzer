import { application } from '../application/bootstrap';
import { sampleSummary } from '../adapters/sample-recording';
import { uploadQueue } from '../upload-queue';

/* What the Recordings library loads: every page of the session list, and the takes Practice saved. */

/** The whole session list, page after page, and the sample recording when this browser lists it. */
export async function listAll() {
  const sample = sampleSummary().catch((error) => {
    console.warn('The sample recording did not load; Recordings lists the rest.', error);
    return null;
  });
  const data = await listSavedSessions();
  const row = await sample;
  return row ? { ...data, items: data.items.concat(row) } : data;
}

export async function listSavedSessions() {
  let data = await application.listSessions();
  while (data.next_cursor) {
    const page = await application.listSessions(data.next_cursor);
    data = { ...data, items: data.items.concat(page.items), next_cursor: page.next_cursor };
  }
  return data;
}

/**
 * The ids of the takes Practice saved, for the Practice filter; null when they did not load, so
 * the library keeps its last list and the rest still loads.
 */
export function practiceIds(): Promise<Record<string, boolean> | null> {
  return Promise.resolve()
    .then(() => application.listPracticeRecords())
    .then(
      (data) => {
        const ids: Record<string, boolean> = {};
        for (const record of data.items || []) if (record.session_id) ids[record.session_id] = true;
        return ids;
      },
      (error) => {
        console.warn(
          'Practice takes did not load; the Practice filter keeps its last list.',
          error
        );
        return null;
      }
    );
}

/**
 * Follows the analyses the application is running, so a take saved before a reload or on another
 * device shows as its row. A job the page follows already keeps its entry. When they do not load,
 * the library still loads and each take shows once its analysis ends.
 */
export function adoptActiveJobs(): Promise<void> {
  return Promise.resolve()
    .then(() => application.listActiveJobs())
    .then(
      (data) => {
        for (const job of data.items)
          if (!uploadQueue.jobs.has(job.id)) uploadQueue.adopt(job.id, job.name);
      },
      (error) => {
        console.warn(
          'Active analyses did not load; Recordings lists each take once its analysis ends.',
          error
        );
      }
    );
}
