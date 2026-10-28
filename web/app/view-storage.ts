// Per-device view state (collapsed panels, open disclosures) kept in
// localStorage. Storage that throws (private mode, blocked site data) reads
// as nothing stored and drops writes, so the view falls back to its default.

export function readViewState(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch (_err) {
    return null;
  }
}

export function writeViewState(key: string, value: string) {
  try {
    window.localStorage.setItem(key, value);
  } catch (_err) {
  }
}
