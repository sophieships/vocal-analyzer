import { APP_CANCELED } from '../shared/cancellation';
import { ApplicationError } from '../application/contracts';
import type { Contracts } from '../application/contracts';
import type { TakeLogRecord, TakePatch, TakeWriter } from '../application/take-log';
import { storageError } from './blobs';
import { request, transaction, type StoreTransaction } from './database';
import { holdLock } from '../shared/web-locks';

const TAKE_STORES = ['takes', 'chunks'] as const;
const FLUSH_INTERVAL_MS = 500;
/** Audio queued behind a running flush beyond this length fails the take rather than grow memory. */
const MAX_PENDING_SECONDS = 10;
type TakeStore = (typeof TAKE_STORES)[number];
/**
 * The logs this page writes or saves, by lock name, where the browser has no Web Locks. This page's
 * recovery then leaves them alone. Another tab does not know they are held and still lists them.
 */
const heldInPage = new Set<string>();
function holdInPage(name: string): () => Promise<void> {
  heldInPage.add(name);
  return () => {
    heldInPage.delete(name);
    return Promise.resolve();
  };
}

export interface LoggedTake {
  id: string;
  /** Null for a log this version cannot read; its bytes can be downloaded or discarded, not saved. */
  record: TakeLogRecord | null;
}

/** The take log's operations that do not depend on IndexedDB, which the memory take log also has. */
export type TakeLogOperations = Pick<
  TakeLog,
  'open' | 'list' | 'metadata' | 'read' | 'update' | 'withLock' | 'remove' | 'forget'
>;

/**
 * Opens the one take log of Practice takes and browser-release recordings. Version 2 added each
 * row's `owner`: the version 1 rows were browser-release recordings. Practice takes logged in the
 * former `<name>-practice-takes` database move in on open, and that database is then deleted.
 */
export async function openTakeLog(
  options: { indexedDB?: IDBFactory; name?: string; locks?: LockManager | null } = {}
): Promise<TakeLog> {
  const factory = options.indexedDB ?? globalThis.indexedDB;
  if (!factory)
    throw new ApplicationError('STORAGE_UNAVAILABLE', 'This browser needs IndexedDB support.');
  const prefix = options.name ?? 'vocal-analyzer';
  const opening = factory.open(`${prefix}-takes`, 2);
  opening.onupgradeneeded = (event) => {
    for (const store of TAKE_STORES) {
      if (!opening.result.objectStoreNames.contains(store)) opening.result.createObjectStore(store);
    }
    if (event.oldVersion === 1) {
      const cursor = opening.transaction!.objectStore('takes').openCursor();
      cursor.onsuccess = () => {
        const entry = cursor.result;
        if (!entry) return;
        if (entry.value && typeof entry.value === 'object')
          entry.update({ ...entry.value, owner: 'recording' });
        entry.continue();
      };
    }
  };
  const db = await request(opening).catch(storageError);
  db.onversionchange = () => db.close();
  try {
    await movePracticeTakes(factory, `${prefix}-practice-takes`, db);
  } catch (error) {
    db.close();
    throw error;
  }
  return new TakeLog(
    db,
    options.locks === undefined ? (globalThis.navigator?.locks ?? null) : options.locks
  );
}

/**
 * Copies the rows of the former Practice take log that are not in `into` yet, then deletes it. A
 * crash before the delete leaves both copies, and the next open copies nothing twice.
 */
async function movePracticeTakes(
  factory: IDBFactory,
  name: string,
  into: IDBDatabase
): Promise<void> {
  let absent = false;
  const opening = factory.open(name);
  // Opening a database that does not exist creates it; aborting that creation leaves nothing behind.
  opening.onupgradeneeded = () => {
    absent = true;
    opening.transaction!.abort();
  };
  const legacy = await request(opening).catch((error) => {
    if (absent) return null;
    return storageError(error);
  });
  if (!legacy) return;
  if (TAKE_STORES.every((store) => legacy.objectStoreNames.contains(store))) {
    const rows = await transaction<Record<TakeStore, [IDBValidKey[], unknown[]]>, TakeStore>(
      legacy,
      [...TAKE_STORES],
      'readonly',
      async (tx) => {
        const read = async (store: TakeStore): Promise<[IDBValidKey[], unknown[]]> => [
          await request(tx.objectStore(store).getAllKeys()),
          await request(tx.objectStore(store).getAll()),
        ];
        return { takes: await read('takes'), chunks: await read('chunks') };
      }
    );
    await transaction<void, TakeStore>(into, [...TAKE_STORES], 'readwrite', async (tx) => {
      for (const store of TAKE_STORES) {
        const [keys, values] = rows[store];
        for (const [index, key] of keys.entries()) {
          if ((await request(tx.objectStore(store).getKey(key))) !== undefined) continue;
          const value = values[index];
          await request(
            tx
              .objectStore(store)
              .add(
                store === 'takes' && value && typeof value === 'object'
                  ? { ...value, owner: 'practice' }
                  : value,
                key
              )
          );
        }
      }
    });
  }
  legacy.close();
  await request(factory.deleteDatabase(name));
}

function readable(value: unknown): TakeLogRecord | null {
  const row = value as Partial<TakeLogRecord> | undefined;
  if (
    !row ||
    row.version !== 1 ||
    typeof row.id !== 'string' ||
    typeof row.startedAt !== 'string' ||
    !Number.isInteger(row.sampleRate) ||
    row.sampleRate! <= 0 ||
    !Number.isInteger(row.maxSamples) ||
    !Number.isInteger(row.sampleCount) ||
    !Number.isInteger(row.chunkCount) ||
    !row.settings ||
    typeof row.settings !== 'object' ||
    !(row.label === null || typeof row.label === 'string') ||
    !(row.owner === 'recording' || (row.owner === 'practice' && row.context))
  )
    return null;
  return row as TakeLogRecord;
}
const chunkRange = (id: string) => IDBKeyRange.bound([id], [id, []]);

async function readMetadata(tx: StoreTransaction, id: string) {
  const stored: unknown = await request(tx.objectStore('takes').get(id));
  // A log with chunks but no header can still be downloaded or discarded.
  if (stored === undefined && !(await request(tx.objectStore('chunks').count(chunkRange(id)))))
    throw new ApplicationError(
      'NOT_FOUND',
      'This unsaved recording was already saved or discarded.',
      404
    );
  return readable(stored);
}

/**
 * Append-only copies of live takes while they are recorded, so a take survives a closed,
 * killed or evicted tab. The log lives in its own IndexedDB database, next to the recording
 * store. The capture holds a Web Lock named for its log until its writer closes; `list` leaves
 * those logs out. A log is deleted only by `remove`: after the take was saved, or when the user
 * discards it.
 */
export class TakeLog {
  constructor(
    readonly database: IDBDatabase,
    private readonly locks: LockManager | null
  ) {}
  close(): void {
    this.database.close();
  }
  private lockName(id: string): string {
    return `${this.database.name}:take:${id}`;
  }
  private run<T>(
    mode: IDBTransactionMode,
    operation: (tx: StoreTransaction) => Promise<T>
  ): Promise<T> {
    return transaction<T, TakeStore>(this.database, [...TAKE_STORES], mode, operation);
  }

  async update(id: string, patch: TakePatch, signal?: AbortSignal): Promise<void> {
    signal?.throwIfAborted();
    const snapshot = structuredClone(patch);
    await this.run('readwrite', async (tx) => {
      const abort = () => tx.abort();
      signal?.addEventListener('abort', abort, { once: true });
      tx.addEventListener('complete', () => signal?.removeEventListener('abort', abort));
      tx.addEventListener('abort', () => signal?.removeEventListener('abort', abort));
      const store = tx.objectStore('takes');
      const row = await request(store.get(id));
      signal?.throwIfAborted();
      if (!row) throw new ApplicationError('NOT_FOUND', 'The take log is missing.', 404);
      await request(store.put({ ...row, ...snapshot }, id));
    });
  }

  async open(
    context: Contracts['TakeContext'],
    take: Pick<TakeLogRecord, 'sampleRate' | 'maxSamples' | 'settings' | 'label'>,
    onFailure: (error: unknown) => void
  ): Promise<TakeWriter> {
    const writer = this.begin(take, onFailure, context);
    try {
      await writer.ready;
    } catch (error) {
      try {
        await writer.close();
      } finally {
        throw error;
      }
    }
    return writer;
  }

  begin(
    take: Pick<TakeLogRecord, 'sampleRate' | 'maxSamples' | 'settings' | 'label'>,
    onFailure: (error: unknown) => void,
    context?: Contracts['TakeContext']
  ): TakeWriter & { ready: Promise<unknown> } {
    const id = context?.record_id ?? crypto.randomUUID();
    const startedAt = context?.started_at ?? new Date().toISOString();
    const locked = this.locks
      ? holdLock(this.locks, this.lockName(id))
      : Promise.resolve(holdInPage(this.lockName(id)));
    let writing: Promise<unknown> = locked;
    let pending: ArrayBuffer[] = [];
    let pendingSamples = 0;
    let flushing = false;
    let failed = false;
    let ending: Promise<void> | undefined;
    const write = (batch: ArrayBuffer[]) =>
      this.run('readwrite', async (tx) => {
        const takes = tx.objectStore('takes');
        const chunks = tx.objectStore('chunks');
        const stored: TakeLogRecord | undefined = await request(takes.get(id));
        const row: TakeLogRecord = stored ?? {
          version: 1,
          owner: context ? 'practice' : 'recording',
          id,
          startedAt,
          ...take,
          context,
          sampleCount: 0,
          chunkCount: 0,
        };
        const samples = batch.reduce((total, chunk) => total + chunk.byteLength / 2, 0);
        if (row.sampleCount + samples > row.maxSamples)
          throw new ApplicationError(
            'RESOURCE_EXHAUSTED',
            'The recording is longer than its recording limit.'
          );
        for (const chunk of batch) await request(chunks.add(chunk, [id, row.chunkCount++]));
        row.sampleCount += samples;
        await request(takes.put(row, id));
      });
    if (context) writing = writing.then(() => write([]));
    const ready = writing;
    const fail = (error: unknown) => {
      if (failed) return;
      failed = true;
      pending = [];
      pendingSamples = 0;
      stopFlushing();
      queueMicrotask(() => onFailure(error));
    };
    // One flush runs at a time; appends made during it wait for the next one.
    let flushAgain = false;
    const flush = (): Promise<unknown> => {
      if (flushing || failed || !pending.length) return writing;
      const batch = pending;
      pending = [];
      pendingSamples = 0;
      flushing = true;
      writing = writing
        .then(() => write(batch))
        .catch(fail)
        .finally(() => {
          flushing = false;
          if (flushAgain) {
            flushAgain = false;
            void flush();
          }
        });
      return writing;
    };
    // A hidden page's timers are throttled or frozen, so hiding or leaving the page writes the
    // queue as soon as the running write, if any, finishes.
    const flushNow = () => {
      if (flushing) flushAgain = true;
      else void flush();
    };
    const page = globalThis as Partial<Pick<Window, 'addEventListener' | 'removeEventListener'>>;
    const flushWhenHidden = () => {
      if (globalThis.document?.visibilityState === 'hidden') flushNow();
    };
    const interval = setInterval(() => {
      void flush();
    }, FLUSH_INTERVAL_MS);
    page.addEventListener?.('pagehide', flushNow);
    globalThis.document?.addEventListener('visibilitychange', flushWhenHidden);
    function stopFlushing() {
      clearInterval(interval);
      page.removeEventListener?.('pagehide', flushNow);
      globalThis.document?.removeEventListener('visibilitychange', flushWhenHidden);
    }
    let updating = Promise.resolve();
    const finishWrites = async () => {
      stopFlushing();
      await writing;
      await flush();
      await updating;
    };
    const end = () => {
      ending ??= (async () => {
        stopFlushing();
        const release = await locked;
        try {
          await finishWrites();
        } finally {
          await release();
        }
      })();
      return ending;
    };
    return {
      id,
      ready,
      update: (patch) => {
        const snapshot = structuredClone(patch);
        const controller = new AbortController();
        let timer: ReturnType<typeof setTimeout>;
        const deadline = new Promise<never>((_resolve, reject) => {
          timer = setTimeout(() => {
            const error = new ApplicationError(
              'STORAGE_TIMEOUT',
              'The take context could not be saved within 10 seconds. Save again to retry.'
            );
            reject(error);
            controller.abort(APP_CANCELED);
          }, 10000);
        });
        const write = updating
          .catch(() => {})
          .then(() => this.update(id, snapshot, controller.signal));
        updating = Promise.race([write, deadline]).finally(() => clearTimeout(timer));
        return updating;
      },
      flush: finishWrites,
      append(pcm) {
        if (failed || ending) return;
        pending.push(pcm);
        pendingSamples += pcm.byteLength / 2;
        if (flushing && pendingSamples > MAX_PENDING_SECONDS * take.sampleRate) {
          fail(
            new ApplicationError(
              'RESOURCE_EXHAUSTED',
              `Browser storage has not accepted the last ${MAX_PENDING_SECONDS} seconds of the recording.`
            )
          );
        }
      },
      close: end,
      remove: () => {
        if (ending) return ending.catch(() => {}).then(() => this.remove(id));
        ending = (async () => {
          const release = await locked;
          await finishWrites().catch(() => {});
          await this.deleteRows(id);
          await release();
        })().catch((error) => {
          ending = undefined;
          throw error;
        });
        return ending;
      },
    };
  }

  /** Logs that no running capture holds, oldest first. */
  async list(includeOwned = false): Promise<LoggedTake[]> {
    const held = this.locks
      ? new Set(((await this.locks.query()).held ?? []).map((lock) => lock.name))
      : new Set(heldInPage);
    const { records, chunkIds } = await this.run('readonly', async (tx) => {
      const records: unknown[] = await request(tx.objectStore('takes').getAll());
      const keys = (await request(tx.objectStore('chunks').getAllKeys())) as [string, number][];
      return { records, chunkIds: keys.map((key) => String(key[0])) };
    });
    const found = new Map<string, TakeLogRecord | null>();
    for (const value of records) {
      const record = readable(value);
      const id = record?.id ?? (value as { id?: unknown } | null)?.id;
      if (typeof id === 'string') found.set(id, record);
    }
    // Chunks without a readable record are still offered.
    for (const id of chunkIds) if (!found.has(id)) found.set(id, null);
    return [...found]
      .filter(([id]) => includeOwned || !held.has(this.lockName(id)))
      .map(([id, record]) => ({ id, record }))
      .sort((a, b) => (a.record?.startedAt ?? '').localeCompare(b.record?.startedAt ?? ''));
  }

  metadata(id: string) {
    return this.run('readonly', (tx) => readMetadata(tx, id));
  }

  async read(id: string): Promise<{ record: TakeLogRecord | null; chunks: ArrayBuffer[] }> {
    return this.run('readonly', async (tx) => {
      const [record, chunks] = await Promise.all([
        readMetadata(tx, id),
        request(tx.objectStore('chunks').getAll(chunkRange(id))),
      ]);
      return { record, chunks };
    });
  }

  /**
   * Runs `operation` while holding the log's lock, so a log is saved once even when two tabs
   * offer it. Throws `TAKE_BUSY` while a capture or another tab holds it.
   */
  async withLock<T>(
    id: string,
    operation: (remove: () => Promise<void>) => Promise<T>
  ): Promise<T> {
    const name = this.lockName(id);
    const release = this.locks
      ? await holdLock(this.locks, name, { ifAvailable: true })
      : !heldInPage.has(name) && holdInPage(name);
    if (!release)
      throw new ApplicationError(
        'TAKE_BUSY',
        'This recording is being saved or recorded in another tab.'
      );
    try {
      return await operation(() => this.deleteRows(id));
    } finally {
      await release();
    }
  }

  async remove(id: string): Promise<void> {
    await this.withLock(id, (remove) => remove());
  }

  /**
   * Deletes the Practice take of a deleted record. A take that a tab is saving now stays; that
   * save finds the record deleted.
   */
  async forget(recordId: string): Promise<void> {
    await this.remove(recordId).catch((error) => {
      if (!(error instanceof ApplicationError && error.code === 'TAKE_BUSY')) throw error;
    });
  }

  private async deleteRows(id: string): Promise<void> {
    await this.run('readwrite', async (tx) => {
      await request(tx.objectStore('chunks').delete(chunkRange(id)));
      await request(tx.objectStore('takes').delete(id));
    });
  }
}
