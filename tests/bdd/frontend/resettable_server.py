"""The resettable environment: the real Worker app and send gate on SQLite, in Python.

The product itself answers `/__niy006_test/*`, as it does on the local service. This
adds only `POST /__bdd/reset`, which swaps in an app with an empty database.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import uvicorn

from browser_journey_support import Journey
from local_worker import loopback_listener
from next_is_you.storage import TAIPEI


def empty_app() -> Any:
    journey = Journey()
    journey.now = datetime.now(TAIPEI)
    # A Journey reads the real hospital page unless told not to.
    journey.gate.env.pop("NTUH_READER_ENABLED", None)
    return journey.app()


class ResettableApp:
    def __init__(self) -> None:
        self.app = empty_app()

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http" or scope["path"] != "/__bdd/reset":
            await self.app(scope, receive, send)
            return
        self.app = empty_app()
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})


if __name__ == "__main__":
    with loopback_listener() as (listener, origin):
        print(f"Serving on {origin}", flush=True)
        uvicorn.Server(
            uvicorn.Config(ResettableApp(), log_level="error", lifespan="off")
        ).run(sockets=[listener])
