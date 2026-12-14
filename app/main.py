"""Local server entrypoint."""
from __future__ import annotations

import uvicorn

from app.api.app import create_app
from app.config import Settings

settings = Settings.load()
app = create_app()


def main() -> None:
    uvicorn.run(app, host=settings.host, port=settings.port, log_level=settings.log_level.lower())


if __name__ == "__main__":
    main()
