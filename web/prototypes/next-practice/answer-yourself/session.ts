import { exampleVoice } from '../kit/audio';
import { type Conversation, daysFrom, emptyConversation, exampleConversation } from './model';

const DATABASE = 'prototype-answer-yourself';
const STORE = 'conversation';
const KEY = 'mine';

/** Days the example has been moved forward, so a reviewer can see a question return. */
let skippedDays = 0;

const example = () =>
  exampleConversation(new Date(), (hz, seed) => exampleVoice({ hz, seconds: 5, seed }));

export const session = {
  talk: example(),
  /** False once the browser has refused to store something, such as in a private window. */
  stored: true,
  today: () => daysFrom(new Date(), skippedDays),
};

export const skipAhead = (days: number) => {
  skippedDays += days;
};

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DATABASE, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(STORE);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(new Error('The browser refused to open its storage.'));
  });
}

/**
 * Reads what is stored and lets `next` replace it within one transaction, so a second tab can
 * neither overwrite newer answers nor bring deleted ones back.
 */
async function inStore(
  next: (saved: Conversation | undefined, store: IDBObjectStore) => void
): Promise<void> {
  const database = await open();
  try {
    await new Promise<void>((resolve, reject) => {
      const transaction = database.transaction(STORE, 'readwrite');
      const store = transaction.objectStore(STORE);
      const request = store.get(KEY) as IDBRequest<Conversation | undefined>;
      request.onsuccess = () => {
        try {
          next(request.result, store);
        } catch {
          transaction.abort();
        }
      };
      transaction.oncomplete = () => resolve();
      transaction.onabort = () => reject(new Error('The browser could not store this.'));
    });
  } finally {
    database.close();
  }
}

/** Shows the person's own conversation if this browser has one. Otherwise the example stays. */
export async function load(): Promise<void> {
  try {
    await inStore((saved) => {
      if (saved) session.talk = saved;
    });
  } catch {
    session.stored = false;
  }
}

/** Begins the person's own conversation, or opens the one that another tab already began. */
export async function startOwn(): Promise<void> {
  skippedDays = 0;
  let own = emptyConversation(session.today());
  try {
    await inStore((saved, store) => {
      if (saved) own = saved;
      else store.put(own, KEY);
    });
    session.stored = true;
  } catch {
    session.stored = false;
  }
  session.talk = own;
}

export type Outcome = 'kept' | 'only here' | 'gone';

/**
 * Applies a change to the newest stored conversation. "only here" means that the browser refused,
 * so the change lasts until the page closes. "gone" means another tab deleted everything.
 */
export async function change(apply: (talk: Conversation) => void): Promise<Outcome> {
  if (session.talk.example) {
    apply(session.talk);
    return 'kept';
  }
  let talk: Conversation | undefined;
  try {
    await inStore((saved, store) => {
      // After a refusal the page holds more than the browser does, so the page's copy leads.
      talk = session.stored ? saved : session.talk;
      if (!talk) return;
      apply(talk);
      store.put(talk, KEY);
    });
  } catch {
    if (session.talk !== talk) apply(session.talk);
    session.stored = false;
    return 'only here';
  }
  session.talk = talk ?? example();
  session.stored = true;
  return talk ? 'kept' : 'gone';
}

/** Deletes everything the person kept. Returns false when the browser refused. */
export async function deleteAll(): Promise<boolean> {
  try {
    await inStore((_saved, store) => store.delete(KEY));
  } catch {
    return false;
  }
  session.talk = example();
  return true;
}
