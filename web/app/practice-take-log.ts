// The take log Practice writes, recovery reads and a delete in Recordings clears.
import { applicationMode } from './application/mode';
import { openTakeLog, type TakeLogOperations } from './storage/takes';
import { memoryTakeLog } from './storage/memory-takes';

export const SITE_STORAGE_BLOCKED =
  'This browser blocks site storage. An unsaved take is lost if the page closes.';

let opened: Promise<TakeLogOperations> | undefined;
let memory: TakeLogOperations | undefined;

/**
 * The page's take log. In the installed app a take also streams to the server, so when IndexedDB
 * does not open, Practice keeps its takes in memory for the page's life. The browser release keeps
 * records and recordings in IndexedDB too, so there a failed open refuses the take, and the next
 * call opens the log again.
 */
export function practiceTakeLog(): Promise<TakeLogOperations> {
  return (opened ??= openTakeLog().catch((error) => {
    if (applicationMode === 'http') {
      console.warn('The take log could not be opened; Practice keeps takes in memory.', error);
      return (memory = memoryTakeLog());
    }
    opened = undefined;
    throw error;
  }));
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
