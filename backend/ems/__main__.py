import os
import sqlite3
import sys
from pathlib import Path

import uvicorn

from .alpaca import AlpacaPaper
from .app import WrongDatabase, create_app
from .example import build as build_example
from .store import Store

DATA = Path(__file__).resolve().parents[2] / "data"
KEYS = ("APCA_API_KEY_ID", "APCA_API_SECRET_KEY")

example = sys.argv[1:] == ["--example"]
if sys.argv[1:] and not example:
    sys.exit("Usage: python -m ems [--example]")
key, secret = (os.environ.get(name, "").strip() for name in KEYS)
if bool(key) != bool(secret):
    sys.exit(f"Set both {KEYS[0]} and {KEYS[1]} to use Alpaca, or neither.")
broker = AlpacaPaper(key, secret) if key and not example else None

# Apart from each other, so made-up trades never mix with those at Alpaca.
default = DATA / ("alpaca-paper.db" if broker else "mango.db")
path = DATA / "example.db" if example else Path(os.environ.get("MANGO_DB", default))
if example and not path.exists():
    print("Making the example account. This takes about 20 seconds, and only happens once.")
    build_example(path)

try:
    app = create_app(store=Store(path), broker=broker)
except sqlite3.OperationalError as error:
    sys.exit(f"Could not open {path}: {error}. Is Mango already running?")
except WrongDatabase as error:
    sys.exit(f"Cannot use {path}: {error}. Set MANGO_DB to a different file.")

if broker:
    print("Stocks and options go to your Alpaca paper account. The rest is simulated.")
print(f"Saving to {path}")
# Local only: there is no login yet.
uvicorn.run(app, host="127.0.0.1", port=8000)
