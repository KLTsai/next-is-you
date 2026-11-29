"""The fake HTTP response the LINE clients read, shared by the tests that stub their fetch."""

from __future__ import annotations

import json
from typing import Any


class FakeResponse:
    """A fetch response with a JSON body.

    `status` defaults to 200 and `ok` follows it unless the test sets it.
    """

    def __init__(self, payload: Any, *, status: int = 200, ok: bool | None = None):
        self.status = status
        self.ok = 200 <= status < 300 if ok is None else ok
        self.payload = payload

    async def text(self) -> str:
        return json.dumps(self.payload)
