from __future__ import annotations

from time import sleep

import httpx


def fetch(client: httpx.Client, url: str) -> bytes:
    """
    Retry transient failures, leaving invalid source data to fail validation.
    """
    for attempt in range(3):
        try:
            response = client.get(url)
            response.raise_for_status()
            return response.content
        except httpx.HTTPStatusError as exc:
            if attempt == 2 or (
                exc.response.status_code < 500 and exc.response.status_code != 429
            ):
                raise
        except httpx.TransportError:
            if attempt == 2:
                raise
        sleep(2**attempt)
    raise RuntimeError(f"Could not download {url}")
