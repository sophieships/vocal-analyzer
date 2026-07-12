"""Canonical platform paths for durable vocal-analyzer user data."""

from pathlib import Path
from typing import Final

from platformdirs import user_data_dir

DATA_APP_NAME: Final = "vocal-analyzer"

# Resolve once so every durable store in this process agrees on the same root.
# Individual stores keep accepting explicit paths/roots for tests and tooling.
DEFAULT_DATA_ROOT: Final = Path(user_data_dir(DATA_APP_NAME))
