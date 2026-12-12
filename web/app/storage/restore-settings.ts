/*
 * The scalar settings a backup restore puts in (restore.ts), by the rule of the installed app's
 * backup_config.py `restored_config`: the goal, the classification display and the analysis
 * defaults, named as the installed restore names them in `replaced`.
 */
import { ApplicationError, validateSettings } from '../application/contracts';
import type { AnalysisSettings, Contracts } from '../application/contracts';
import { catalogDefaults } from '../application/catalog-defaults';

type AppConfig = Contracts['AppConfig'];
/** The fields of the config each named setting covers. */
const FIELDS: Record<
  string,
  { top: Array<keyof AppConfig>; analysis: Array<keyof AnalysisSettings> }
> = {
  goal_profile: {
    top: ['goal_profile', 'goal_profile_chosen', 'goal_profile_origin', 'goal_set_at'],
    analysis: ['goal_profile'],
  },
  show_classification: { top: ['show_classification'], analysis: [] },
  pitch_range: { top: [], analysis: ['pitch_floor', 'pitch_ceiling'] },
  formant_mode: { top: [], analysis: ['formant_mode'] },
  sibilant_method: { top: [], analysis: ['sibilant_method'] },
};

/** JSON equality that ignores the order of object keys. */
export function same(a: unknown, b: unknown): boolean {
  const sorted = (_key: string, value: unknown) =>
    value && typeof value === 'object' && !Array.isArray(value)
      ? Object.fromEntries(Object.entries(value).sort(([x], [y]) => (x < y ? -1 : x > y ? 1 : 0)))
      : value;
  return JSON.stringify(a, sorted) === JSON.stringify(b, sorted);
}

/** The values of setting `name` in `config`. */
export function readSetting(name: string, config: AppConfig): unknown[] {
  return [
    ...FIELDS[name].top.map((key) => config[key] ?? null),
    ...FIELDS[name].analysis.map((key) => config.analysis_settings[key] ?? null),
  ];
}

/** `to` with setting `name` copied from `from`. */
export function copySetting(name: string, from: AppConfig, to: AppConfig): AppConfig {
  const { top, analysis } = FIELDS[name];
  return {
    ...to,
    ...Object.fromEntries(top.map((key) => [key, from[key] ?? null])),
    analysis_settings: {
      ...to.analysis_settings,
      ...Object.fromEntries(analysis.map((key) => [key, from.analysis_settings[key]])),
    },
  };
}

/** `current` with each scalar setting of the backup's config `value` that this build accepts put in, and their names. */
export function restoredConfig(
  current: AppConfig,
  value: unknown
): { config: AppConfig; changed: string[] } {
  let config = current;
  const changed: string[] = [];
  if (!value || typeof value !== 'object' || Array.isArray(value)) return { config, changed };
  const backup = value as Record<string, unknown>;
  const analysis = (
    backup.analysis_settings && typeof backup.analysis_settings === 'object'
      ? backup.analysis_settings
      : {}
  ) as Record<string, unknown>;
  // The backup's values in this device's config shape; each setting below copies only its own fields.
  const source = {
    ...current,
    goal_profile: backup.goal_profile,
    goal_profile_chosen: true,
    goal_set_at:
      backup.goal_set_at ??
      (backup.goal_profile === current.goal_profile ? current.goal_set_at : null),
    goal_profile_origin: backup.goal_profile_origin ?? null,
    show_classification: backup.show_classification,
    analysis_settings: {
      ...current.analysis_settings,
      ...analysis,
      goal_profile: backup.goal_profile,
    },
  } as AppConfig;
  const profiles: unknown[] = catalogDefaults.profiles.profiles.map((profile) => profile.key);
  for (const [name, applies] of [
    [
      'goal_profile',
      backup.goal_profile_chosen === true &&
        profiles.includes(backup.goal_profile) &&
        (backup.goal_set_at == null ||
          (typeof backup.goal_set_at === 'number' &&
            backup.goal_set_at > 0 &&
            backup.goal_set_at < 253402300800)),
    ],
    ['show_classification', typeof backup.show_classification === 'boolean'],
    [
      'pitch_range',
      typeof analysis.pitch_floor === 'number' && typeof analysis.pitch_ceiling === 'number',
    ],
    ['formant_mode', typeof analysis.formant_mode === 'string'],
    ['sibilant_method', typeof analysis.sibilant_method === 'string'],
  ] as const) {
    if (!applies) continue;
    const candidate = copySetting(name, source, config);
    try {
      validateSettings(candidate.analysis_settings);
    } catch (error) {
      // As in the installed restore, a value this build does not accept leaves the setting as it is.
      if (error instanceof ApplicationError && error.code === 'CONTRACT_INVALID') continue;
      throw error;
    }
    if (same(readSetting(name, candidate), readSetting(name, config))) continue;
    config = candidate;
    changed.push(name);
  }
  return { config, changed };
}
