"""
Download, refresh and rebuild Northern Ireland Assembly written answers.
"""

from __future__ import annotations

from datetime import date, timedelta

import httpx
import typer
from click import ClickException
from pydantic_store import PydanticDBM

from pyscraper.scraper_http import DEFAULT_DELAY, ScrapePaused, ScraperClient
from pyscraper.settings import settings

from .answers import PublishedAnswer
from .convert import write_transcripts
from .download import DateRange, cached_days, download

app = typer.Typer()
cache_dir = settings.parldata_path / "cmpages" / "ni_wrans"
output_dir = settings.parldata_path / "scrapedxml" / "ni-written"


def run(
    period: DateRange | None = None, refresh: bool = False, delay: float = DEFAULT_DELAY
) -> None:
    """
    Without a period, use only previously saved responses and published details.
    """
    if period is None and not any(cache_dir.glob("????-??-??_????-??-??.json")):
        raise ClickException(f"No cached responses in {cache_dir}")
    cache_dir.mkdir(parents=True, exist_ok=True)
    try:
        with PydanticDBM[PublishedAnswer](cache_dir / "details.sqlite") as details:
            if period is None:
                written = write_transcripts(cached_days(cache_dir), output_dir, details)
            else:
                with httpx.Client(
                    timeout=60,
                    headers={
                        "User-Agent": "mySociety parlparse (https://github.com/mysociety/parlparse)"
                    },
                ) as session:
                    client = ScraperClient(session, delay)
                    download(client, cache_dir, period, refresh)
                    written = write_transcripts(
                        cached_days(cache_dir, period), output_dir, details, client
                    )
    except (httpx.HTTPError, ValueError, ScrapePaused) as error:
        raise ClickException(str(error)) from error
    typer.echo(f"{written} XML files updated")


@app.command()
def convert_date_range(
    start_date: str = typer.Option(..., help="First answer date (YYYY-MM-DD)"),
    end_date: str = typer.Option(..., help="Last answer date (YYYY-MM-DD)"),
    force_refresh: bool = False,
    delay: float = typer.Option(
        DEFAULT_DELAY, min=0, help="Minimum gap between requests in seconds"
    ),
) -> None:
    """
    Convert all answers in an inclusive range, fetching uncached data.
    """
    try:
        period = DateRange(date.fromisoformat(start_date), date.fromisoformat(end_date))
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error
    run(period, force_refresh, delay)


@app.command()
def update(delay: float = typer.Option(DEFAULT_DELAY, min=0)) -> None:
    """
    Refresh the last four weeks through today to pick up corrections.
    """
    today = date.today()
    run(DateRange(today - timedelta(days=27), today), refresh=True, delay=delay)


@app.command()
def rebuild() -> None:
    """
    Rebuild all cached days offline.
    """
    run()


if __name__ == "__main__":
    app()
