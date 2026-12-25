// Arrays are typeof "object" too, so a plain-object check keeps a malformed
// value (e.g. a report section serialized as a list) from slipping past a shape guard.
export function isRecord(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === 'object' && !Array.isArray(value);
}
