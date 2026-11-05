"""Where the page says audio goes, per build and page host, through jsdom.

``tests/web_golden/audio_privacy.mjs`` bundles ``web/app/audio-privacy.ts`` for the installed
build and the browser build and runs it on a page at a loopback host, another host and the
browser version's site. Each case asserts the sentence for live voice, the one for added files
and first run's Privacy step. The surfaces that show them are covered by
``test_practice_interruptions_js.py``, ``test_studio_library_states_dom.py`` and
``test_first_run_dom.py``.
"""

from __future__ import annotations

import pytest

from tests.test_web.test_studio_app_dom import REPO_ROOT, run_studio_case

HARNESS = REPO_ROOT / "tests" / "web_golden" / "audio_privacy.mjs"


@pytest.mark.parametrize("case", ["installed-here", "installed-elsewhere", "browser-build"])
def test_where_audio_goes(case: str) -> None:
    run_studio_case(HARNESS, case)
