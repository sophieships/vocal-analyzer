// The take log Practice writes, recovery reads and a delete in Recordings clears.
import { applicationMode } from './application/mode';
import { openTakeLog, type TakeLogOperations } from './storage/takes';
import { memoryTakeLog } from './storage/memory-takes';

export const SITE_STORAGE_BLOCKED =
  'This browser blocks site storage. An unsaved take is lost if the page closes.';

let stored: Promise<TakeLogOperations> | undefined;
let memory: TakeLogOperations | undefined;

/** The take log in IndexedDB. When it does not open, the next call opens it again. */
export function storedTakeLog(): Promise<TakeLogOperations> {
  return (stored ??= openTakeLog().catch((error) => {
    stored = undefined;
    throw error;
  }));
}

/**
 * The log Practice writes its takes to. In the installed app a take also streams to the server, so
 * when IndexedDB does not open, Practice keeps its takes in memory for the page's life. The browser
 * release keeps records and recordings in IndexedDB too, so there a failed open refuses the take.
 */
export async function practiceTakeLog(): Promise<TakeLogOperations> {
  if (memory) return memory;
  try {
    return await storedTakeLog();
  } catch (error) {
    if (applicationMode !== 'http') throw error;
    console.warn('The take log could not be opened; Practice keeps takes in memory.', error);
    return (memory ??= memoryTakeLog());
  }
}

/** True once Practice keeps its takes in memory. */
export const takeLogInMemory = () => memory !== undefined;

/** Removes the take-log rows of a practice record deleted on this device. */
export async function forgetTake(recordId: string): Promise<void> {
  try {
    await (await practiceTakeLog()).forget(recordId);
  } catch (error) {
    console.warn(
      "The deleted record's unsaved take could not be removed; recovery removes it.",
      error
    );
  }
}
