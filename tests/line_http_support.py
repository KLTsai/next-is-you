"""The LINE fakes shared by tests: the fetch response, the push API and bot info."""

from __future__ import annotations

import json
from typing import Any, Awaitable, Callable

from next_is_you.line_messaging import LinePushHttpResponse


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


class RecordingLineTransport:
    """LINE's push and quota APIs: records each request, answers as the test says."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.answer: LinePushHttpResponse | Exception = LinePushHttpResponse(
            status_code=200, request_id="fixture-request"
        )
        # Runs once, inside the next request, before LINE answers it.
        self.on_push: Callable[[], Awaitable[None] | None] | None = None
        # By URL; an account with no monthly quota unless the test says.
        self.quota_answers: dict[str, LinePushHttpResponse | Exception] = {}
        self.quota_requests: list[tuple[str, dict[str, str]]] = []

    async def post(
        self, url: str, *, headers: dict[str, str], body: str
    ) -> LinePushHttpResponse:
        self.requests.append({"url": url, "headers": headers, "body": body})
        action, self.on_push = self.on_push, None
        if action is not None:
            waiting = action()
            if waiting is not None:
                await waiting
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    async def get(self, url: str, *, headers: dict[str, str]) -> LinePushHttpResponse:
        self.quota_requests.append((url, headers))
        answer = self.quota_answers.get(
            url, LinePushHttpResponse(status_code=200, body='{"type":"none"}')
        )
        if isinstance(answer, Exception):
            raise answer
        return answer

    def pushes(self) -> list[dict[str, Any]]:
        return [json.loads(request["body"]) for request in self.requests]

    def texts(self) -> list[str]:
        return [push["messages"][0]["text"] for push in self.pushes()]


class FakeBotInfo:
    """Answers LINE's bot info lookup with the basic ID a token belongs to."""

    def __init__(self, accounts: dict[str, str | None]) -> None:
        self.accounts = accounts
        self.lookups: list[str] = []

    async def basic_id(self, channel_access_token: str) -> str | None:
        self.lookups.append(channel_access_token)
        return self.accounts.get(channel_access_token)
