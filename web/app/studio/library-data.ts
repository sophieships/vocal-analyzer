import {application} from '../application/bootstrap';
import {uploadQueue} from '../upload-queue';

export async function adoptActiveJobs() {
  const data = await application.listActiveJobs();
  for (const job of data.items) uploadQueue.adopt(job.id, job.name);
}

/* What the Recordings library loads: every page of the session list, and the takes Practice saved. */

/** The whole session list, page after page. */
export async function listAll() {
  let data = await application.listSessions();
  while (data.next_cursor) {
    const page = await application.listSessions(data.next_cursor);
    data = {...data, items: data.items.concat(page.items), next_cursor: page.next_cursor};
  }
  return data;
}

/**
 * The ids of the takes Practice saved, for the Practice filter; null when they did not load, so
 * the library keeps its last list and the rest still loads.
 */
export function practiceIds(): Promise<Record<string, boolean> | null> {
  return Promise.resolve().then(() => application.listPracticeRecords()).then(data => {
    const ids: Record<string, boolean> = {};
    for (const record of data.items || []) if (record.session_id) ids[record.session_id] = true;
    return ids;
  }, error => {
    console.warn('Practice takes did not load; the Practice filter keeps its last list.', error);
    return null;
  });
}
