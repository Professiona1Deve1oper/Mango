import uvicorn

from .app import create_app

# Local only: there is no login yet.
uvicorn.run(create_app(), host="127.0.0.1", port=8000)
