import { ApplicationError, validate } from '../application/contracts';
import type { Contracts } from '../application/contracts';
import catalogs from '../application/catalog.json';

const catalog = catalogs.catalog;
validate('Catalog', catalog);
const fieldIds = new Set(catalog.fields.map(field => field.key));
function invalid(message: string): never { throw new ApplicationError('PREFERENCES_INVALID', message); }

function validateLayouts(layout: Contracts['Preferences']['layout'] | null): void {
  for (const [surfaceId, blocks] of Object.entries(layout ?? {})) {
    const surface = catalog.surfaces.find(item => item.surface === surfaceId);
    if (!surface) invalid(`Unknown layout surface: ${surfaceId}.`);
    if (blocks.length > surface.max_blocks) invalid(`Too many blocks on ${surfaceId}.`);
    const ids = new Set<string>();
    const types = new Set<string>();
    for (const block of blocks) {
      const type = surface.block_types.find(item => item.type === block.type);
      if (!type) invalid(`Block ${block.type} is unavailable on ${surfaceId}.`);
      if (!block.id || ids.has(block.id)) invalid(`Layout block identities must be nonempty and unique on ${surfaceId}.`);
      if (type.singleton && types.has(block.type)) invalid(`Block ${block.type} may appear once on ${surfaceId}.`);
      const fields = block.fields ?? [];
      if (fields.length && !type.accepts_fields) invalid(`Block ${block.type} does not accept metric fields.`);
      const legal = type.allowed_fields.length ? new Set<string>(type.allowed_fields) : fieldIds;
      if (fields.some(field => !legal.has(field))) invalid(`Block ${block.type} contains an unavailable metric field.`);
      ids.add(block.id); types.add(block.type);
    }
  }
}
function validateBands(overrides: Contracts['PreferencesPatch']['target_overrides']): void {
  for (const band of Object.values(overrides ?? {})) {
    if (band && band.low != null && band.high != null && band.low >= band.high) invalid('Target lower bounds must be smaller than upper bounds.');
  }
}
export function validatePreferencesPatch(value: unknown): Contracts['PreferencesPatch'] {
  const patch = validate('PreferencesPatch', value);
  validateLayouts(patch.layout);
  validateBands(patch.target_overrides);
  return patch;
}
export function validatePreferences(value: unknown): Contracts['Preferences'] {
  const preferences = validate('Preferences', value);
  validateLayouts(preferences.layout);
  validateBands(preferences.target_overrides);
  for (const [surface, display] of Object.entries(preferences.surface_display ?? {})) {
    if (!catalog.surfaces.some(item => item.surface === surface)) invalid(`Unknown display surface: ${surface}.`);
    if (display.gender_coding != null && !['inherit', 'on', 'off'].includes(display.gender_coding)) invalid('Unknown gender coding preference.');
    if (display.feedback_mode != null && !['guide', 'glance', 'blind'].includes(display.feedback_mode)) invalid('Unknown feedback mode.');
  }
  const display = preferences.display;
  if (display?.resonance_unit != null && !['dispersion_hz', 'vtl_cm'].includes(display.resonance_unit)) invalid('Unknown resonance display unit.');
  if (display?.default_timeline_zoom != null && !['phrase', 'full'].includes(display.default_timeline_zoom)) invalid('Unknown timeline zoom.');
  return preferences;
}
