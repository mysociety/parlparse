"""
Pacing and bounded retries for sequential HTTPX scrapers.
"""

from __future__ import annotations

import logging
import math
import random
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Protocol

import httpx

logger = logging.getLogger(__name__)
DEFAULT_DELAY = 0.5
MAX_ATTEMPTS = 3
MAX_WAIT = 300


class GetClient(Protocol):
    """
    The GET interface shared by HTTPX and the paced client.
    """

    def get(
        self, url: str, *, params: Mapping[str, str | int] | None = None
    ) -> httpx.Response: ...


class ScrapePaused(RuntimeError):
    """
    Stop the run rather than continuing with another URL.
    """


def retry_after_seconds(value: str | None) -> float:
    """
    Parse Retry-After as seconds or an HTTP date. Ignore malformed hints.
    """
    if not value:
        return 0
    if value.isascii() and value.isdecimal():
        return float(value)
    try:
        target = parsedate_to_datetime(value)
        if target.tzinfo is None:
            target = target.replace(tzinfo=UTC)
        return max(0, (target - datetime.now(UTC)).total_seconds())
    except (ValueError, TypeError, OverflowError):
        return 0


class ScraperClient:
    """
    Wrap an open HTTPX client, sharing one delay across all hosts and retries.
    """

    def __init__(self, client: httpx.Client, delay: float = DEFAULT_DELAY) -> None:
        if not math.isfinite(delay) or delay < 0:
            raise ValueError("Request delay must be finite and non-negative")
        self.client = client
        self.delay = delay
        self.started = False

    def get(
        self, url: str, *, params: Mapping[str, str | int] | None = None
    ) -> httpx.Response:
        wait = self.delay
        attempt = 0
        while True:
            attempt += 1
            if self.started:
                time.sleep(wait + random.uniform(0, 0.25))
            self.started = True
            retry_after = 0.0
            try:
                response = self.client.get(url, params=params)
            except (
                httpx.TimeoutException,
                httpx.NetworkError,
                httpx.RemoteProtocolError,
            ) as error:
                reason = str(error) or type(error).__name__
            else:
                if (
                    response.status_code not in {408, 429}
                    and not response.is_server_error
                ):
                    return response
                reason = f"HTTP {response.status_code}"
                retry_after = retry_after_seconds(response.headers.get("Retry-After"))

            if retry_after > MAX_WAIT:
                raise ScrapePaused(
                    f"{url} returned {reason}. Retry after {retry_after:.0f} seconds."
                )
            if attempt == MAX_ATTEMPTS:
                raise ScrapePaused(
                    f"Stopping after {attempt} failed attempts at {url} ({reason})"
                )
            wait = max(self.delay, 2**attempt, retry_after)
            logger.warning("%s at %s. Retrying in %.1f seconds", reason, url, wait)
