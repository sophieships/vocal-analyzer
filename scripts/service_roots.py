"""Print the service's data root, config root and backups root, one per line.

The deploy and backup scripts run this with a slot's venv Python, so the roots come from
the same helpers the server uses. The backups root sits beside the data root and is named
after it with a ``-backups`` suffix.
"""

from vocal_analyzer.config import get_config_path
from vocal_analyzer.storage.paths import DEFAULT_DATA_ROOT

data_root = DEFAULT_DATA_ROOT.resolve()
print(data_root)
print(get_config_path().parent.resolve())
print(data_root.parent / f"{data_root.name}-backups")
