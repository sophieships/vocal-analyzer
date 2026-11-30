from sqlite3 import Connection

from pydantic import BaseModel

BaseModel.model_config  # Pydantic reads model configuration when building subclasses.
Connection.row_factory  # sqlite3 reads this setting when creating cursors.
