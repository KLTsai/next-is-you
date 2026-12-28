"""The log line of a failed request to the hospital (#540).

Fixture/mock evidence: the request is answered by a fake, never by the hospital.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

import pytest

from next_is_you.ntuh_reader import (
    FetchedPage,
    PageRequest,
    WorkersFetcher,
    detail_page_url,
    selector_page_url,
)
from next_is_you.schedule_page_store import FAILED, PageReader, PageStore
from local_do_sql import LocalSql

SERVICE_ID = "SYNTHETIC123"


def _fetcher(send) -> WorkersFetcher:
    ticks = iter((100.0, 119.5))
    return WorkersFetcher(send, clock=lambda: next(ticks))


def _answers(page: FetchedPage):
    async def send(request: PageRequest) -> FetchedPage:
        return page

    return send


def _raises(error: BaseException):
    async def send(request: PageRequest) -> FetchedPage:
        raise error

    return send


def _lines(capsys: pytest.CaptureFixture[str]) -> list[dict]:
    return [json.loads(line) for line in capsys.readouterr().out.splitlines()]


def _failed_line(kind: str, **how: object) -> dict:
    return {
        "event": "hospital_request_failed",
        "request": kind,
        **how,
        "elapsed_ms": 19500,
    }


def test_a_non_200_detail_page_logs_its_status_and_no_link_id(capsys):
    fetch = _fetcher(_answers(FetchedPage(522, "")))

    page = asyncio.run(fetch(PageRequest(detail_page_url(SERVICE_ID))))

    assert page.status == 522
    out = capsys.readouterr().out
    assert SERVICE_ID not in out
    assert json.loads(out) == _failed_line("detail_page", http_status=522)


@pytest.mark.parametrize(
    "error", [OSError("https://example.invalid/?q=1"), asyncio.CancelledError()]
)
def test_a_detail_page_request_that_throws_logs_the_error_type(capsys, error):
    fetch = _fetcher(_raises(error))

    with pytest.raises(type(error)):
        asyncio.run(fetch(PageRequest(detail_page_url(SERVICE_ID))))

    assert _lines(capsys) == [_failed_line("detail_page", error=type(error).__name__)]


def test_an_answered_request_logs_nothing(capsys):
    fetch = _fetcher(_answers(FetchedPage(200, "<html></html>")))

    asyncio.run(fetch(PageRequest(selector_page_url())))

    assert capsys.readouterr().out == ""


async def _store_step(fetch: WorkersFetcher):
    now = datetime(2026, 12, 28, 2, 21, tzinfo=timezone.utc)
    return await PageReader(PageStore(LocalSql()), fetch, lambda: now).read("MED")


def test_a_non_200_schedule_page_in_the_store_step_is_logged(capsys):
    result = asyncio.run(_store_step(_fetcher(_answers(FetchedPage(522, "")))))

    assert result.status == FAILED
    assert _lines(capsys) == [_failed_line("schedule_page", http_status=522)]


def test_a_thrown_fetch_in_the_store_step_is_logged(capsys):
    with pytest.raises(OSError):
        asyncio.run(_store_step(_fetcher(_raises(OSError()))))

    assert _lines(capsys) == [_failed_line("schedule_page", error="OSError")]


def test_a_body_that_breaks_off_in_the_store_step_is_logged(capsys):
    async def body():
        yield b"<html>"
        raise OSError

    page = FetchedPage(200, "", stream=body())

    with pytest.raises(OSError):
        asyncio.run(_store_step(_fetcher(_answers(page))))

    assert _lines(capsys) == [_failed_line("schedule_page", error="OSError")]
