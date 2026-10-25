"""The Studio transport line built from a stored report."""

from __future__ import annotations

import json
import subprocess
import textwrap
from pathlib import Path

import pytest


@pytest.mark.requires_node
def test_transport_meta_built_from_stored_result() -> None:
    """The meta line reads "duration · sample rate · analyzed date" from the
    stored analysis result, so a history session whose audio sidecar is gone
    still gets a complete line (it used to carry only the duration plus a
    "loaded from history" tag); with nothing available it falls back."""
    script = textwrap.dedent(
        """
        const {buildTransportMeta} = require('./web/app/studio/transport-meta.ts');
        const full = buildTransportMeta({
          timestamp: '2026-04-11T10:00:00+00:00',
          result: { metrics: [
            { key: 'duration_seconds', value: 329.4 },
            { key: 'sample_rate', value: 44100 },
          ] },
        });
        const integerKhz = buildTransportMeta({
          result: { metrics: [{ key: 'sample_rate', value: 48000 }] },
        });
        const listDuration = buildTransportMeta({ duration_seconds: 61 });
        const empty = buildTransportMeta({});
        console.log(JSON.stringify({ full, integerKhz, listDuration, empty }));
        """
    )
    completed = subprocess.run(
        ["node", "--import", "tsx", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        cwd=Path.cwd(),
    )
    result = json.loads(completed.stdout.strip())
    assert result["full"].startswith("5:12 · 44.1 kHz · analyzed ")
    assert result["integerKhz"] == "48 kHz"
    assert result["listDuration"] == "1:01"
    assert result["empty"] == "analyzed locally"
