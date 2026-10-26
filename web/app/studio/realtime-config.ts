import {application} from '../application/bootstrap';
import type {Contracts} from '../application/contracts';

// Every submission (upload, re-run, live session) reads the analysis settings fresh from the
// shared config, so a Settings change applies to the next take without a reload.
export async function collectSettingsObject() {
  return (await application.getConfig()).analysis_settings;
}

export async function getRealtimeConfig(): Promise<Contracts["RealtimeStart"]> {
  const settings = await collectSettingsObject();
  const pitchFloor = Number(settings.pitch_floor || 75);
  const pitchCeiling = Number(settings.pitch_ceiling || 600);
  return {
    ...settings,
    schema_version: 'realtime-config-v1',
    channel_count: 1,
    pitch_floor_hz: Number.isFinite(pitchFloor) ? pitchFloor : 75,
    pitch_ceiling_hz: Number.isFinite(pitchCeiling) ? pitchCeiling : 600,
    enabled_metrics: [
      'levels',
      'pitch',
      'rolling_pitch',
      'sibilants',
      'quality',
      'resonance',
    ],
    rolling_window_s: 2.0,
    packet_duration_s: 0.02,
    profile: settings.goal_profile ?? undefined,
  };
}
