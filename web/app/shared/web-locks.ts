/**
 * Requests a Web Lock and resolves once it is granted. The lock stays held until the returned
 * release function is called; its promise settles when the lock manager has released the lock.
 * With `ifAvailable`, resolves null when another holder has the lock.
 */
export function holdLock(
  locks: LockManager,
  name: string,
  options: LockOptions & { ifAvailable: true }
): Promise<(() => Promise<void>) | null>;
export function holdLock(
  locks: LockManager,
  name: string,
  options?: LockOptions
): Promise<() => Promise<void>>;
export function holdLock(
  locks: LockManager,
  name: string,
  options: LockOptions = {}
): Promise<(() => Promise<void>) | null> {
  return new Promise((resolve, reject) => {
    const held: Promise<unknown> = locks.request(name, options, async (lock) => {
      if (!lock) {
        resolve(null);
        return;
      }
      await new Promise<void>((release) =>
        resolve(async () => {
          release();
          await held;
        })
      );
    });
    held.catch(reject);
  });
}

/**
 * Held by the Practice page while its recap offers Save or Discard for a held take, so take
 * recovery in another tab leaves that take to the recap.
 */
export function heldRecapLock(jobId: string): string {
  return `vocal-held-recap:${jobId}`;
}
