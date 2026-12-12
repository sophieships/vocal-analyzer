import { ApplicationError } from '../application/contracts';
import type { TakeLogRecord } from '../application/take-log';
import type { TakeLogOperations } from './takes';

/**
 * A take log kept in page memory, for the installed app when the browser does not open IndexedDB.
 * The take's audio also streams to the server, so only a take whose page closes before Save is lost.
 * A take is owned by its writer until the writer closes, as the IndexedDB log's lock does.
 */
export function memoryTakeLog(): TakeLogOperations {
  const takes = new Map<string, { record: TakeLogRecord; chunks: ArrayBuffer[] }>();
  const busy = new Set<string>();
  const entry = (id: string) => {
    const take = takes.get(id);
    if (!take)
      throw new ApplicationError(
        'NOT_FOUND',
        'This unsaved recording was already saved or discarded.',
        404
      );
    return take;
  };
  const log: TakeLogOperations = {
    open: (context, take, onFailure) =>
      new Promise((resolve) => {
        const id = context.record_id;
        const record: TakeLogRecord = {
          version: 1,
          owner: 'practice',
          id,
          startedAt: context.started_at,
          ...structuredClone(take),
          context: structuredClone(context),
          sampleCount: 0,
          chunkCount: 0,
        };
        takes.set(id, { record, chunks: [] });
        busy.add(id);
        let failed = false;
        resolve({
          id,
          update: (patch) => log.update(id, patch),
          flush: () => Promise.resolve(),
          append(pcm) {
            const stored = takes.get(id);
            if (failed || !stored || !busy.has(id)) return;
            if (stored.record.sampleCount + pcm.byteLength / 2 > stored.record.maxSamples) {
              failed = true;
              queueMicrotask(() =>
                onFailure(
                  new ApplicationError(
                    'RESOURCE_EXHAUSTED',
                    'The recording is longer than its recording limit.'
                  )
                )
              );
              return;
            }
            stored.chunks.push(pcm.slice(0));
            stored.record.sampleCount += pcm.byteLength / 2;
            stored.record.chunkCount++;
          },
          close() {
            busy.delete(id);
            return Promise.resolve();
          },
          remove() {
            busy.delete(id);
            takes.delete(id);
            return Promise.resolve();
          },
        });
      }),
    list: (includeOwned = false) =>
      new Promise((resolve) => {
        const list = [...takes.values()]
          .filter((take) => includeOwned || !busy.has(take.record.id))
          .map((take) => ({ id: take.record.id, record: structuredClone(take.record) }))
          .sort((a, b) => a.record.startedAt.localeCompare(b.record.startedAt));
        resolve(list);
      }),
    metadata: (id) => new Promise((resolve) => resolve(structuredClone(entry(id).record))),
    read: (id) =>
      new Promise((resolve) => {
        const take = entry(id);
        resolve({ record: structuredClone(take.record), chunks: [...take.chunks] });
      }),
    update: (id, patch) =>
      new Promise<void>((resolve) => {
        Object.assign(entry(id).record, structuredClone(patch));
        resolve();
      }),
    async withLock(id, operation) {
      if (busy.has(id))
        throw new ApplicationError(
          'TAKE_BUSY',
          'This recording is being saved or recorded in another tab.'
        );
      busy.add(id);
      try {
        return await operation(() => {
          takes.delete(id);
          return Promise.resolve();
        });
      } finally {
        busy.delete(id);
      }
    },
    remove: (id) => log.withLock(id, async (remove) => remove()),
    forget(recordId) {
      if (!busy.has(recordId)) takes.delete(recordId);
      return Promise.resolve();
    },
  };
  return log;
}
