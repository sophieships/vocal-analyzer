"""Command-line interface; ``vocal-analyzer serve`` starts the web server from here too."""

import os

# huggingface_hub reads this once, when it is first imported, so it is set before any
# command can import it. A value the user already set is kept.
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
