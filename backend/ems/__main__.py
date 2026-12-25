import os
import sqlite3
import sys
from pathlib import Path

import uvicorn

from .app import create_app
from .store import Store

DEFAULT_DATABASE = Path(__file__).resolve().parents[2] / "data" / "mango.db"
path = Path(os.environ.get("MANGO_DB", DEFAULT_DATABASE))

try:
    store = Store(path)
except sqlite3.OperationalError as error:
    sys.exit(f"Could not open {path}: {error}. Is Mango already running?")

print(f"Saving to {path}")
# Local only: there is no login yet.
uvicorn.run(create_app(store=store), host="127.0.0.1", port=8000)
