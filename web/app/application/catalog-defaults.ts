import catalogData from './catalog.json';
import { validate } from './contracts';

/**
 * The browser version's built-in values from catalog.json: the config of someone who never changed a
 * setting, the goal profiles, the default preferences and the exercise libraries.
 */
export const catalogDefaults = {
  config: validate('AppConfig', catalogData.config),
  profiles: validate('Profiles', catalogData.profiles),
  preferences: validate('Preferences', catalogData.preferences),
  // Keyed by goal profile: with no saved sessions the library differs only by the goal's direction.
  exercises: Object.fromEntries(
    Object.entries(catalogData.exercises).map(([key, library]) => [
      key,
      validate('ExerciseLibrary', library),
    ])
  ),
};
