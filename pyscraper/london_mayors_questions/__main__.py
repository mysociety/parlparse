"""
Download and convert London Mayor's Questions.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Annotated

import httpx
import typer
from click import ClickException
from pydantic_store import PydanticDBM

from pyscraper.scraper_http import ScrapePaused, ScraperClient
from pyscraper.settings import settings

from .models import QuestionEntry
from .pipeline import export, update_cache
from .scraper import discover

app = typer.Typer(no_args_is_help=True)
CACHE_PATH = (
    settings.parldata_path / "cmpages" / "london_mayors_questions" / "questions.sqlite"
)
OUTPUT_DIR = settings.parldata_path / "scrapedxml" / "london-mayors-questions"
Output = Annotated[Path, typer.Option("--outdir", file_okay=False)]
Delay = Annotated[
    float, typer.Option(min=1, help="Minimum seconds between question requests")
]


def question_cache() -> PydanticDBM[QuestionEntry]:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    return PydanticDBM[QuestionEntry](CACHE_PATH)


def parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise typer.BadParameter("Expected YYYY-MM-DD") from error


def run(
    start: date, end: date, outdir: Path, delay: float, force_refresh: bool
) -> None:
    if start > end:
        raise typer.BadParameter("Start date must be on or before end date")
    try:
        with (
            question_cache() as cache,
            httpx.Client(
                timeout=60,
                follow_redirects=True,
                headers={
                    "User-Agent": "mySociety parlparse (https://github.com/mysociety/parlparse)"
                },
            ) as session,
        ):
            client = ScraperClient(session, delay=max(delay, 5))
            found: set[str] = set()
            for slug in discover(client, start, end):
                if slug not in cache:
                    cache[slug] = QuestionEntry()
                found.add(slug)
            client.delay = delay
            failures = update_cache(cache, client, found, date.today(), force_refresh)
            written = export(cache, outdir)
    except (ScrapePaused, httpx.HTTPError, ValueError) as error:
        raise ClickException(str(error)) from error
    typer.echo(f"{written} XML files updated")
    if failures:
        raise ClickException(f"Failed to fetch {len(failures)} questions")


@app.command()
def convert_date_range(
    start_date: str = typer.Option(...),
    end_date: str = typer.Option(...),
    outdir: Output = OUTPUT_DIR,
    delay: Delay = 1,
    force_refresh: bool = False,
) -> None:
    """
    Discover questions in an inclusive meeting date range and revisit pending answers.
    """
    run(parse_date(start_date), parse_date(end_date), outdir, delay, force_refresh)


@app.command()
def update(outdir: Output = OUTPUT_DIR, delay: Delay = 1) -> None:
    """
    Discover the last seven days and revisit older pending questions.
    """
    today = date.today()
    run(today - timedelta(days=6), today, outdir, delay, False)


@app.command()
def rebuild(
    outdir: Output = OUTPUT_DIR,
    start_date: str | None = None,
    end_date: str | None = None,
) -> None:
    """
    Regenerate cached XML offline, optionally limited by answer dates.
    """
    start = parse_date(start_date) if start_date else None
    end = parse_date(end_date) if end_date else None
    if start and end and start > end:
        raise typer.BadParameter("Start date must be on or before end date")
    with question_cache() as cache:
        written = export(cache, outdir, rebuild=True, start=start, end=end)
    typer.echo(f"{written} XML files updated")


@app.command()
def unanswered_count() -> None:
    """
    Count downloaded questions still awaiting a substantive answer.
    """
    with question_cache() as cache:
        missing = pending = 0
        for entry in cache.values():
            if entry.question is None:
                missing += 1
            elif not entry.answer_dates:
                pending += 1
        typer.echo(
            f"{pending} unanswered questions out of {len(cache) - missing} downloaded, {missing} awaiting download"
        )


if __name__ == "__main__":
    app()
