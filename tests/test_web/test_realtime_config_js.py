"""Every submission reads the shared analysis settings fresh (studio/realtime-config.ts)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from tests.test_web.ts_source import extract_function_source, javascript_source

REALTIME_CONFIG_PATH = Path("web/app/studio/realtime-config.ts")


@pytest.mark.requires_node
def test_submissions_read_fresh_shared_settings() -> None:
    source = javascript_source(REALTIME_CONFIG_PATH)
    functions = "\n".join(
        extract_function_source(source, signature)
        for signature in (
            "async function collectSettingsObject()",
            "async function getRealtimeConfig()",
        )
    )
    script = (
        functions
        + r"""
const assert = require('node:assert/strict');
let settings = {pitch_floor: 80, pitch_ceiling: 500, formant_mode: 'per_vowel',
  adaptive_pitch: false, optimize_formant_ceiling: true, model: 'small', backend: 'auto',
  goal_profile: 'androgynous_reference', sibilant_method: 'off', alignment_backend: 'mfa',
  alignment_language: 'en', speaker_similarity_method: 'cosine', speaker_reference: 'voice'};
const application = {getConfig: async () => ({analysis_settings: {...settings}})};
global.fetch = async () => ({ok: true, json: async () => ({analysis_settings: {...settings}})});
(async () => {
  const upload = await collectSettingsObject();
  const rerun = await collectSettingsObject();
  assert.deepEqual(upload, rerun);
  const live = await getRealtimeConfig();
  for (const [key, value] of Object.entries(settings)) {
    assert.equal(live[key], value);
    assert.equal(upload[key], value);
  }
  settings.model = 'medium';
  const next = await collectSettingsObject();
  assert.equal(next.model, 'medium');
})().catch(error => { console.error(error); process.exit(1); });
"""
    )
    subprocess.run(
        ["node", "--import", "tsx", "-e", script], check=True, capture_output=True, text=True
    )
