import { ApplicationError } from './contracts';
import type { AnalysisSettings, Contracts } from './contracts';
import type { AnalysisProvenance } from '../storage/types';

/**
 * What a browser job records about its analysis when it is created: the settings, the config, the
 * catalog profile with the preferences it is resolved against, the runtime identity and the models.
 * The worker builds its task from it.
 */
export function jobProvenance(
  profiles: Contracts['Profiles'], settings: AnalysisSettings, config: Contracts['AppConfig'], preferences: Contracts['Preferences'],
  runtime: AnalysisProvenance['runtime'], models: AnalysisProvenance['models'],
): AnalysisProvenance {
  const profile = profiles.profiles.find(profile => profile.key === (settings.goal_profile ?? config.goal_profile));
  if (!profile) throw new ApplicationError('PROFILE_INVALID', 'Unknown analysis profile.');
  return {settings: structuredClone(settings), config: {...config}, profile: {...profile, preferences}, runtime, models};
}
