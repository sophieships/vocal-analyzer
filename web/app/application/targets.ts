import catalog from './catalog.json';
import { ApplicationError, validate } from './contracts';
import type { Contracts } from './contracts';

type Band = { low: number; high: number };
const profiles = validate('Profiles', catalog.profiles);

/**
 * A profile band with a saved override applied: each bound the override sets replaces the profile's,
 * and an override that leaves low at or above high is ignored.
 */
export function effectiveBand(base: Band, override?: { low?: number | null; high?: number | null } | null): Band {
  const low = override?.low ?? base.low;
  const high = override?.high ?? base.high;
  return low < high ? { low, high } : { low: base.low, high: base.high };
}

/**
 * Practice targets for the configured goal profile with the saved band overrides applied,
 * resolved from the catalog without the analysis runtime. Mirrors resolve_effective_profile
 * followed by present_targets; tests/test_web/test_target_resolver.py checks them against each other.
 */
export function resolveTargets(
  config: Pick<Contracts['AppConfig'], 'goal_profile'>,
  preferences: Pick<Contracts['Preferences'], 'target_overrides'>,
): Contracts['Targets'] {
  const profile = profiles.profiles.find(item => item.key === config.goal_profile);
  if (!profile) throw new ApplicationError('PROFILE_INVALID', 'Unknown goal profile.');
  const overrides = preferences.target_overrides ?? {};
  const band = (metric: string): Band | null => {
    const base = profile.target_bands[metric];
    return base ? effectiveBand(base, overrides[metric]) : null;
  };
  return {
    targets: { pitch: band('pitch'), resonance: band('resonance'), expressiveness: band('expressiveness') },
    target_directions: { ...profile.target_directions },
  };
}
