from __future__ import annotations

from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from unittest.mock import Mock

import httpx
import pytest

from pyscraper import scraper_http
from pyscraper.scraper_http import ScrapePaused, ScraperClient, retry_after_seconds

URL = "https://example.test/search"


@pytest.fixture
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    waits: list[float] = []
    monkeypatch.setattr(scraper_http.time, "sleep", waits.append)
    monkeypatch.setattr(scraper_http.random, "uniform", lambda low, high: 0.1)
    return waits


def test_pacing_retry_after_and_reset(sleeps: list[float]) -> None:
    respond = Mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": "12"}),
            httpx.Response(200),
            httpx.Response(404),
        ]
    )
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        paced = ScraperClient(client)
        assert paced.get(URL, params={"Page": 2}).status_code == 200
        assert paced.get("https://other.test/question").status_code == 404
    assert sleeps == [12.1, 0.6]
    assert respond.call_args_list[1].args[0].url.params["Page"] == "2"


def test_retry_after_date(monkeypatch: pytest.MonkeyPatch) -> None:
    now = datetime(2026, 1, 2, tzinfo=UTC)
    monkeypatch.setattr(scraper_http, "datetime", Mock(now=Mock(return_value=now)))
    assert (
        retry_after_seconds(format_datetime(now + timedelta(seconds=90), usegmt=True))
        == 90
    )
    assert retry_after_seconds("not a date") == 0


def test_timeout_and_server_error_backoff(sleeps: list[float]) -> None:
    respond = Mock(
        side_effect=[
            httpx.ReadTimeout("timeout"),
            httpx.Response(503),
            httpx.Response(200),
        ]
    )
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        assert ScraperClient(client, delay=3).get(URL).is_success
    assert sleeps == [3.1, 4.1]


def test_long_wait_stops_immediately(sleeps: list[float]) -> None:
    respond = Mock(return_value=httpx.Response(503, headers={"Retry-After": "900"}))
    with (
        httpx.Client(transport=httpx.MockTransport(respond)) as client,
        pytest.raises(ScrapePaused, match="900"),
    ):
        ScraperClient(client).get(URL)
    assert not sleeps
    respond.assert_called_once()
