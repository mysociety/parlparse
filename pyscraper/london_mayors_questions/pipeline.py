"""
Keep one SQLite entry per slug and rebuild complete days after changes.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import MutableMapping
from datetime import date, timedelta
from pathlib import Path

import httpx

from pyscraper.scraper_http import GetClient, ScrapePaused

from .config import get_config
from .models import QuestionEntry
from .scraper import fetch_question
from .transcript import build_transcript, write_transcript

Cache = MutableMapping[str, QuestionEntry]
logger = logging.getLogger(__name__)


def update_cache(
    cache: Cache,
    client: GetClient,
    found: set[str],
    today: date,
    force_refresh: bool = False,
) -> list[str]:
    """
    Incomplete questions stay in the queue even after leaving the discovery window.
    """
    failures: list[str] = []
    consecutive = 0
    for slug in sorted(cache):
        entry = cache[slug]
        if not (force_refresh and slug in found) and (
            entry.answer_dates or entry.retry_on > today
        ):
            continue
        try:
            page = fetch_question(client, slug)
            if entry.answer_dates - page.answer_dates:
                raise ValueError("Previously published answer missing")
        except (httpx.HTTPError, ValueError) as error:
            logger.error("Failed to fetch %s: %s", slug, error)
            failures.append(slug)
            consecutive += 1
            if consecutive >= 3:
                raise ScrapePaused(
                    "Three consecutive London question failures"
                ) from error
            continue
        consecutive = 0
        entry.checks += 1
        entry.retry_on = today + timedelta(days=7 if entry.checks >= 14 else 1)
        if page.answer_dates and page != entry.question:
            entry.needs_export = True
        entry.question = page
        cache[slug] = entry
    return failures


def export(
    cache: Cache,
    output: Path,
    *,
    rebuild: bool = False,
    start: date | None = None,
    end: date | None = None,
) -> int:
    """
    Index slugs by date without retaining the archive's HTML in memory.
    Clear outstanding exports only once all affected files are safe on disk.
    """
    index: dict[date, list[str]] = defaultdict(list)
    dirty: set[date] = set()
    pending: list[str] = []
    for slug, entry in cache.items():
        for day in entry.answer_dates:
            if (not start or day >= start) and (not end or day <= end):
                index[day].append(slug)
        if entry.needs_export:
            dirty.update(entry.answer_dates)
            pending.append(slug)

    written = 0
    for day, slugs in sorted(index.items()):
        path = output / f"{get_config().xml_file_prefix}{day}.xml"
        if not rebuild and day not in dirty and path.exists():
            continue
        pages = [page for slug in slugs if (page := cache[slug].question) is not None]
        written += write_transcript(build_transcript(day, pages), path)
    for slug in pending:
        entry = cache[slug]
        if entry.answer_dates <= index.keys():
            entry.needs_export = False
            cache[slug] = entry
    return written
