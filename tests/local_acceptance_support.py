"""The local app wiring the local acceptance journeys share."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


SECRET = "local-acceptance-secret-with-more-than-32-bytes"


NOW = datetime(2026, 9, 27, 13, 1, tzinfo=timezone.utc)


NOW_TEXT = "2026-09-27T13:01:00Z"


class LocalTestBindingApp:
    """Enable only the explicit test binding for this in-process HTTP app."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["path"].startswith(("/__niy006_test/", "/api/", "/auth/")):
            scope = {
                **scope,
                "env": {"NIY006_LOCAL_TEST_MODE": "1", "NIY_ENVIRONMENT": "local-test"},
            }
        await self.app(scope, receive, send)
