import { ApplicationError, validate } from '../application/contracts';
import type { Contracts } from '../application/contracts';
import catalogs from '../application/catalog.json';

const catalog = catalogs.catalog;
validate('Catalog', catalog);
const fieldIds = new Set(catalog.fields.map((field) => field.key));
function invalid(message: string): never {
  throw new ApplicationError('PREFERENCES_INVALID', message);
}

// JSON Schema cannot express these two rules, so they mirror the Python ones:
// ui_catalog.validate_layout and TargetOverride's low < high. The cases in
// tests/fixtures/web/contract_rule_cases.json run through both sides.
function validateLayouts(layout: Contracts['Preferences']['layout'] | null): void {
  for (const [surfaceId, blocks] of Object.entries(layout ?? {})) {
    const surface = catalog.surfaces.find((item) => item.surface === surfaceId);
    if (!surface) invalid(`Unknown layout surface: ${surfaceId}.`);
    if (blocks.length > surface.max_blocks) invalid(`Too many blocks on ${surfaceId}.`);
    const ids = new Set<string>();
    const types = new Set<string>();
    for (const block of blocks) {
      const type = surface.block_types.find((item) => item.type === block.type);
      if (!type) invalid(`Block ${block.type} is unavailable on ${surfaceId}.`);
      if (!block.id || ids.has(block.id))
        invalid(`Layout block identities must be nonempty and unique on ${surfaceId}.`);
      if (type.singleton && types.has(block.type))
        invalid(`Block ${block.type} may appear once on ${surfaceId}.`);
      const fields = block.fields ?? [];
      if (fields.length && !type.accepts_fields)
        invalid(`Block ${block.type} does not accept metric fields.`);
      const legal = type.allowed_fields.length ? new Set<string>(type.allowed_fields) : fieldIds;
      if (fields.some((field) => !legal.has(field)))
        invalid(`Block ${block.type} contains an unavailable metric field.`);
      ids.add(block.id);
      types.add(block.type);
    }
  }
}
function validateBands(overrides: Contracts['PreferencesPatch']['target_overrides']): void {
  for (const band of Object.values(overrides ?? {})) {
    if (band && band.low != null && band.high != null && band.low >= band.high)
      invalid('Target lower bounds must be smaller than upper bounds.');
  }
}
export function validatePreferencesPatch(value: unknown): Contracts['PreferencesPatch'] {
  const patch = validate('PreferencesPatch', value);
  validateLayouts(patch.layout);
  validateBands(patch.target_overrides);
  // A new pitch anchor stays within the range target derivation reads; a stored one keeps its bounded read.
  const anchor = patch.target_overrides?.pitch?.anchor,
    [low, high] = catalogs.pitch_anchor_bounds_hz;
  if (anchor != null && !(anchor >= low && anchor <= high))
    invalid(`target_overrides.pitch.anchor must be within ${low}-${high} Hz.`);
  return patch;
}
/** Validated preferences. Ones saved by older builds may carry a `layout.home` or `layout.studio`, which is dropped. */
export function validatePreferences(value: unknown): Contracts['Preferences'] {
  const stored = value as { layout?: Record<string, unknown> } | null;
  if (
    stored?.layout &&
    typeof stored.layout === 'object' &&
    ('home' in stored.layout || 'studio' in stored.layout)
  ) {
    const { home: _home, studio: _studio, ...layout } = stored.layout;
    value = { ...stored, layout };
  }
  const preferences = validate('Preferences', value);
  validateLayouts(preferences.layout);
  validateBands(preferences.target_overrides);
  return preferences;
}

/** The stored preferences with a patch merged in: sections merge by key, and a null entry removes its key. */
export function applyPreferencesPatch(
  current: Contracts['Preferences'],
  patch: Contracts['PreferencesPatch']
): Contracts['Preferences'] {
  const value = structuredClone(current);
  if (patch.display != null) value.display = { ...value.display, ...patch.display };
  if (patch.reading_passage != null) value.reading_passage = patch.reading_passage;
  if (patch.reference_recordings) {
    const references = { ...value.reference_recordings };
    for (const [goal, id] of Object.entries(patch.reference_recordings)) {
      if (id === null) delete references[goal];
      else references[goal] = id;
    }
    value.reference_recordings = references;
  }
  if (patch.layout) value.layout = { ...value.layout, ...patch.layout };
  for (const section of ['surface_display', 'target_overrides'] as const) {
    const updates = patch[section];
    if (!updates) continue;
    const target = { ...value[section] } as Record<string, Record<string, unknown>>;
    for (const [key, update] of Object.entries<(typeof updates)[string]>(updates)) {
      if (update === null) delete target[key];
      else
        target[key] = section === 'surface_display' ? { ...target[key], ...update } : { ...update };
    }
    Object.assign(value, { [section]: target });
  }
  return value;
}
