export function applyFixtureOverrides<T extends object>(defaults: T, overrides?: Partial<T>): T {
  for (const [key, value] of Object.entries(overrides ?? {})) {
    if (value === undefined && Object.hasOwn(defaults, key)) {
      throw new TypeError(`Required fixture field ${key} cannot be undefined`);
    }
  }
  return { ...defaults, ...overrides };
}
