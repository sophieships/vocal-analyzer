import catalogData from './catalog.json';
import { validate } from './contracts';

/**
 * The browser version's built-in values from catalog.json: the config of someone who never changed a
 * setting, the goal profiles and the default preferences.
 */
export const catalogDefaults = {
  config: validate('AppConfig', catalogData.config),
  profiles: validate('Profiles', catalogData.profiles),
  preferences: validate('Preferences', catalogData.preferences),
};
