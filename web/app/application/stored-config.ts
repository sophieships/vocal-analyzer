/*
 * Saves a Settings change to the browser's `app-config` row. getConfig reads that row over the
 * catalog config and adds the device's capabilities, so the row holds only what was saved.
 */
import { validateSettings } from './contracts';
import type { Contracts } from './contracts';
import { catalogDefaults } from './catalog-defaults';
import { settleUnchosenGoalProfile } from './goal-settlement';
import type { BrowserStore } from '../storage/store';

/** Merges `update` into the stored row, after goal settlement, in one readwrite transaction. */
export async function saveConfigUpdate(
  store: BrowserStore,
  update: Contracts['ConfigUpdate']
): Promise<void> {
  await settleUnchosenGoalProfile(store, catalogDefaults.config);
  const { pitch_floor, pitch_ceiling, formant_mode, sibilant_method } = update;
  const analysisDefaults = Object.fromEntries(
    Object.entries({ pitch_floor, pitch_ceiling, formant_mode, sibilant_method }).filter(
      ([, value]) => value != null
    )
  );
  // One transaction reads and writes the row, so overlapping saves in this tab or another each keep the other's fields.
  await store.updateSetting<Partial<Contracts['AppConfig']>>('app-config', (stored) => {
    const { capabilities: _, ...config } = stored ?? structuredClone(catalogDefaults.config);
    if (update.goal_profile != null) {
      if (!config.goal_set_at || config.goal_profile !== update.goal_profile)
        config.goal_set_at = Date.now() / 1000;
      config.goal_profile = update.goal_profile;
      config.goal_profile_chosen = true;
      config.goal_profile_origin = null;
    }
    if (update.show_classification != null) config.show_classification = update.show_classification;
    config.analysis_settings = validateSettings({
      ...(config.analysis_settings ?? catalogDefaults.config.analysis_settings),
      ...analysisDefaults,
      ...(update.goal_profile != null ? { goal_profile: update.goal_profile } : {}),
    });
    return config;
  });
}
