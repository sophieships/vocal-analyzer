"""Compare reads each side's method versions from the saved report (studio/session-model.ts)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tests.test_web.ts_source import extract_function_source, javascript_source

SESSION_MODEL_PATH = Path("web/app/studio/session-model.ts")


@pytest.mark.requires_node
def test_compare_reads_resolved_method_versions_from_saved_report() -> None:
    source = javascript_source(SESSION_MODEL_PATH)
    helpers = "\n".join(
        [
            "const {metricValue} = require('./web/app/studio/metric-value.ts');",
            extract_function_source(source, "function sessionModel(id, payload)"),
        ]
    )
    logic = "const compareLogic = require('./web/app/studio/compare-logic.ts');"
    script = f"""
      globalThis.window = globalThis;
      const recFormat = {{dateLabel: () => 'today', displayName: () => 'take.wav'}};
      const {{captureSummary, sessionHeadlines}} = require('./web/app/application/headlines.ts');
      window.apiClient = {{getSessionAudio: id => '/audio/' + id}};
      {helpers}
      {logic}
      const old = sessionModel('old', {{result: {{analysis: {{}}, method_versions: {{
        f0: '1', formant_dispersion: '1', pitch_expressiveness: '1'
      }}}}}});
      const current = sessionModel('new', {{result: {{analysis: {{}}, method_versions: {{
        f0: '1', formant_dispersion: '2', pitch_expressiveness: '1'
      }}}}}});
      console.log(JSON.stringify(['f0', 'formant_dispersion', 'pitch_expressiveness'].map(
        key => compareLogic.methodChanged(old, current, key)
      )));
    """
    completed = subprocess.run(
        ["node", "--import", "tsx", "-e", script], check=True, capture_output=True, text=True
    )
    assert json.loads(completed.stdout) == [False, True, False]
