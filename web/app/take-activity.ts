// Whether a live take is starting, running or finalizing. Practice owns the
// take and reports it here; other surfaces follow it so their audio never
// plays over a take.
let active = false;
const listeners = new Set<(active: boolean) => void>();

export const takeActivity = {
  active: () => active,
  set(next: boolean) {
    if (next === active) return;
    active = next;
    for (const listener of listeners) listener(active);
  },
  subscribe(listener: (active: boolean) => void) {
    listeners.add(listener);
    return () => { listeners.delete(listener); };
  },
};
