"""
Discover written questions by scheduled date and revisit incomplete entries.
"""

from __future__ import annotations

import logging
import re
from collections.abc import MutableMapping
from datetime import date, timedelta
from typing import NamedTuple

import httpx
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field

from pyscraper.scraper_http import GetClient, ScrapePaused

from .pages import SITES, Entry, parse_question, question_url

logger = logging.getLogger(__name__)
SEARCH_LIMIT = 100


class SearchPage(BaseModel):
    results: list[str] = Field(alias="Results")
    total: int = Field(alias="MaxDisplay", ge=0)
    displayed: int = Field(alias="CurrentDisplay", ge=0)


def search_page(
    client: GetClient, start: date, end: date, page: int, member: str | None
) -> SearchPage:
    response = client.get(
        f"{SITES['en']}/Search/SeeMore",
        params={
            "Type": 7,
            "Start": start.isoformat(),
            "End": end.isoformat(),
            "Page": page,
            "MemberID": member or "-1",
        },
    )
    response.raise_for_status()
    return SearchPage.model_validate_json(response.content)


def search_by_member(client: GetClient, day: date) -> set[str]:
    """
    On exceptionally busy days use the Record's own filter list, including former MSs.
    """
    response = client.get(f"{SITES['en']}/Search/", params={"type": 7})
    response.raise_for_status()
    document = BeautifulSoup(response.text, "lxml")
    members = {str(a["data-memberid"]) for a in document.select("a[data-memberid]")}
    numbers: set[str] = set()
    for member in sorted(members):
        numbers.update(question_numbers(client, day, day, member))
    if len(numbers) < SEARCH_LIMIT:
        raise ValueError(f"Incomplete Senedd member search for {day}")
    return numbers


def question_numbers(
    client: GetClient, start: date, end: date, member: str | None = None
) -> set[str]:
    """
    The Record caps a search at 100 and can return MoreToShow even on the last page.
    Split capped searches before paging to avoid silently skipping questions.
    """
    if end < start:
        raise ValueError("End date precedes start date")
    page = search_page(client, start, end, 1, member)
    if page.total >= SEARCH_LIMIT:
        if member:
            raise ValueError(
                f"Senedd search limit reached for member {member} on {start}"
            )
        if start == end:
            return search_by_member(client, start)
        mid = start + (end - start) // 2
        return question_numbers(client, start, mid) | question_numbers(
            client, mid + timedelta(days=1), end
        )

    numbers: set[str] = set()
    index = 1
    total = page.total
    while True:
        before = len(numbers)
        for box in page.results:
            link = BeautifulSoup(box, "lxml").select_one(".writtenQuestion a.detail")
            match = link and re.search(
                r"/WrittenQuestion/(\d+)$", str(link.get("href"))
            )
            if not match:
                raise ValueError(
                    f"Unexpected Senedd result on page {index} for {start} to {end}"
                )
            numbers.add(match[1])
        if (
            page.total != total
            or len(numbers) > total
            or len(numbers) != page.displayed
            or (total and len(numbers) == before)
        ):
            raise ValueError(
                f"Inconsistent Senedd search results for {start} to {end}, page {index}"
            )
        if len(numbers) == total:
            return numbers
        index += 1
        page = search_page(client, start, end, index, member)


def fetch_entry(client: GetClient, number: str, entry: Entry) -> Entry:
    """
    Save a complete English version even if the Welsh answer has yet to appear.
    """
    english = entry.en
    if english is None:
        page = client.get(question_url(number, "en"))
        page.raise_for_status()
        english = parse_question(page.text, number, "en")
    if english is None:
        return Entry()

    page = client.get(question_url(number, "cy"))
    if page.status_code == 404:
        return Entry(en=english)
    page.raise_for_status()
    cy = parse_question(page.text, number, "cy")
    if cy and (
        cy.answered != english.answered
        or cy.member_id != english.member_id
        or cy.reference != english.reference
    ):
        raise ValueError(f"Mismatched English and Welsh pages for {number}")
    return Entry(en=english, cy=cy)


class UpdateResult(NamedTuple):
    selected: set[str]
    failures: list[str]


def update_cache(
    client: GetClient,
    cache: MutableMapping[str, Entry],
    start: date,
    end: date,
    force_refresh: bool = False,
    *,
    today: date | None = None,
) -> UpdateResult:
    """
    Register discoveries before requesting details so interrupted runs can resume.
    """
    found = question_numbers(client, start, end)
    for number in found:
        if number not in cache:
            cache[number] = Entry()

    today = today or date.today()
    todo: set[str] = set()
    selected = found.copy()
    for number, entry in cache.items():
        if entry.needs_export:
            selected.add(number)
        if entry.complete:
            if force_refresh and number in found:
                todo.add(number)
        elif entry.retry_on <= today:
            todo.add(number)
    failures: list[str] = []
    logger.info("%d found, %d to check", len(found), len(todo))
    consecutive_failures = 0
    for number in sorted(todo, key=int):
        previous = cache[number]
        try:
            entry = fetch_entry(
                client,
                number,
                Entry() if previous.complete else previous,
            )
            if (
                previous.complete
                and previous.en
                and (
                    not entry.en
                    or not entry.cy
                    or entry.en.answered != previous.en.answered
                )
            ):
                raise ValueError(
                    f"Published answer missing or date changed for {number}"
                )
        except (httpx.HTTPError, ValueError) as error:
            logger.error("Cannot update %s: %s", number, error)
            failures.append(number)
            consecutive_failures += 1
            if consecutive_failures >= 3:
                raise ScrapePaused(
                    "Stopping after three consecutive question failures"
                ) from error
            continue
        consecutive_failures = 0
        if entry.complete:
            entry.needs_export = True
            selected.add(number)
        else:
            entry.checks = previous.checks + 1
            entry.retry_on = today + timedelta(days=7 if entry.checks >= 14 else 1)
        cache[number] = entry
    return UpdateResult(selected, failures)
