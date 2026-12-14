"""Install hints for optional extras, shared by the CLI, the server and the engine.

Stdlib-only leaf module: the browser runtime bundles ``engine/`` but not the
CLI or ``capabilities``, so engine modules that raise these hints import them
from here.
"""

from __future__ import annotations

from typing import Final

# ``uv sync --extra <one>`` uninstalls every extra it does not name, so a hint
# that names one extra would remove transcription or speaker similarity. Every
# install hint names the command that installs all of them.
INSTALL_ALL_EXTRAS: Final = (
    "make sync (without make: uv sync --extra web --extra transcribe --extra neural)"
)
TRANSCRIPTION_INSTALL_HINT: Final = (
    f"Install transcription with {INSTALL_ALL_EXTRAS}. User guide: /docs/install#transcription"
)
SPEAKER_SIMILARITY_INSTALL_HINT: Final = (
    f"Install speaker similarity with {INSTALL_ALL_EXTRAS}. "
    "User guide: /docs/install#speaker-similarity-model"
)
WESPEAKER_MODEL_HINT: Final = (
    "Download the model as /docs/install#speaker-similarity-model describes; "
    "docs/neural/wespeaker.md has its source and checksum."
)
