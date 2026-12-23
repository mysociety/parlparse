"""
Download and convert Senedd written questions in both published languages.
"""

from __future__ import annotations

from datetime import date, timedelta

import httpx
import typer
from click import ClickException
from pydantic_store import PydanticDBM

from pyscraper.scraper_http import DEFAULT_DELAY, ScrapePaused, ScraperClient
from pyscraper.settings import settings

from .convert import write_transcripts
from .download import update_cache
from .pages import Entry

app = typer.Typer()
cache_dir = settings.parldata_path / "cmpages" / "senedd_wrans"
output_dir = settings.parldata_path / "scrapedxml" / "senedd-written"


def run(
    start: date | None = None,
    end: date | None = None,
    force_refresh: bool = False,
    delay: float = DEFAULT_DELAY,
) -> None:
    """
    With no dates, rebuild all XML from the local cache without network access.
    """
    cache_dir.mkdir(parents=True, exist_ok=True)
    selected = None
    failures: list[str] = []
    with PydanticDBM[Entry](cache_dir / "questions.sqlite") as cache:
        if start and end:
            with httpx.Client(
                timeout=30,
                headers={
                    "User-Agent": "mySociety parlparse (https://github.com/mysociety/parlparse)"
                },
            ) as client:
                try:
                    result = update_cache(
                        ScraperClient(client, delay), cache, start, end, force_refresh
                    )
                except ScrapePaused as error:
                    raise ClickException(str(error)) from error
                selected = result.selected
                failures = result.failures
        written = write_transcripts(cache, output_dir, selected)
        pending = 0
        for number in list(cache):
            entry = cache[number]
            if entry.needs_export:
                entry.needs_export = False
                cache[number] = entry
            if not entry.complete:
                pending += 1
        typer.echo(f"{written} files updated, {pending} questions pending")
    if failures:
        raise ClickException(f"Could not fetch {len(failures)} questions")


@app.command()
def convert_date_range(
    start_date: str = typer.Option(
        ..., help="First scheduled answer date (YYYY-MM-DD)"
    ),
    end_date: str = typer.Option(..., help="Last scheduled answer date (YYYY-MM-DD)"),
    force_refresh: bool = False,
    delay: float = typer.Option(
        DEFAULT_DELAY, min=0, help="Minimum seconds between requests"
    ),
) -> None:
    """
    Search an inclusive range of scheduled dates and recheck pending questions.
    """
    try:
        start = date.fromisoformat(start_date)
        end = date.fromisoformat(end_date)
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error
    if start > end:
        raise typer.BadParameter("Start date must be on or before end date")
    run(start, end, force_refresh, delay)


@app.command()
def update(
    delay: float = typer.Option(
        DEFAULT_DELAY, min=0, help="Minimum seconds between requests"
    ),
) -> None:
    """
    Search the last four weeks through today and recheck older pending questions.
    """
    today = date.today()
    run(today - timedelta(weeks=4), today, delay=delay)


@app.command()
def rebuild() -> None:
    """
    Recreate both languages from cached answers without contacting the Senedd.
    """
    run()


if __name__ == "__main__":
    app()
