"""The Staging-only copy of a clinic schedule page (#365, #346 decision 2).

Staging's reader Worker has a service binding to a Worker that serves the
committed #205 captures as static assets. When the binding is present, the
schedule GET goes through it instead of to the hospital, so the store step's CPU
can be measured on Staging with no request to NTUH. Production's reader config
has no such binding, and every other request still goes where it went.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs, urlparse

from next_is_you.ntuh_reader import (
    HOSPITAL_ID,
    SCHEDULE_PATH,
    FetchedPage,
    Fetcher,
    PageRequest,
    page_from_response,
)

BINDING = "SCHEDULE_COPY_SOURCE"
# The #205 capture the copy serves, `schedule_<department>_<this>.html`.
CAPTURE_STAMP = "2026-11-25_1015"
# The Staging cron reads the largest offered page.
COPY_DEPARTMENT = "MED"
_ORIGIN = "https://copy-source.invalid"


class CopySourceFetcher:
    """The schedule GET from the copy source; any other request from `fallback`."""

    def __init__(self, source: Any, fallback: Fetcher) -> None:
        self._source = source
        self._fallback = fallback

    async def __call__(self, request: PageRequest) -> FetchedPage:
        if request.method != "GET" or not request.url.startswith(SCHEDULE_PATH):
            return await self._fallback(request)
        query = parse_qs(urlparse(request.url).query)
        department = "".join(c for c in query.get("vDeptCode", [""])[0] if c.isalnum())
        response = await self._source.fetch(
            f"{_ORIGIN}/schedule_{department.lower()}_{CAPTURE_STAMP}.html"
        )
        return await page_from_response(response, stream=request.stream)


def has_copy_source(env: Any) -> bool:
    return binding_of(env, BINDING) is not None


def binding_of(env: Any, name: str) -> Any:
    if isinstance(env, dict):
        return env.get(name)
    return getattr(env, name, None) if env is not None else None


async def read_copy_once(env: Any) -> str | None:
    """One read of the copy on Staging: the cron's whole job. `None` without a copy source.

    It stores the page, then drives every scan step in sequence, each its own
    Durable Object invocation with its own CPU (#366). The answer is the last
    step's outcome as JSON, or the store step's when nothing was stored.
    """
    import json
    from datetime import UTC, datetime

    from next_is_you.schedule_reader_client import reader_name
    from next_is_you.storage import TAIPEI

    if not has_copy_source(env):
        return None
    namespace = binding_of(env, "CLINIC_SCHEDULE_READER")
    stub = namespace.getByName(reader_name(HOSPITAL_ID, COPY_DEPARTMENT))
    stored = str(await stub.store_page_rpc(HOSPITAL_ID, COPY_DEPARTMENT))
    figures = json.loads(stored)
    if figures.get("status") != "stored":
        return stored
    today = datetime.now(UTC).astimezone(TAIPEI).date().isoformat()
    step, last = 0, stored
    while step is not None:
        last = str(
            await stub.scan_step_rpc(
                json.dumps(
                    {
                        "hospital": HOSPITAL_ID,
                        "read_id": figures["read_id"],
                        "step": step,
                        "today": today,
                    }
                )
            )
        )
        step = (
            json.loads(last).get("next_step")
            if json.loads(last)["outcome"] == "advanced"
            else None
        )
    return last
