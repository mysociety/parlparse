"""
CLI for downloading and converting Scottish Parliament written questions.

Use `python -m pyscraper.sp_wrans --help` to see available commands.
"""

from __future__ import annotations

import datetime

import typer

from pyscraper.settings import settings

from .convert import convert_questions_to_xml
from .download import get_written_answered_questions

cache_dir = settings.parldata_path / "cmpages" / "sp_wrans"
output_dir = settings.parldata_path / "scrapedxml" / "sp-written"

FIRST_YEAR = 2011

app = typer.Typer()


def convert_range(
    start_date: datetime.date,
    end_date: datetime.date,
    force_refresh: bool = False,
    verbose: bool = False,
) -> int:
    """
    Write each answer date once, including questions submitted the previous year.
    """
    questions = []
    for year in range(max(FIRST_YEAR, start_date.year - 1), end_date.year + 1):
        if verbose:
            print(f"Fetching written questions for {year}...")
        questions.extend(
            q
            for q in get_written_answered_questions(
                year, cache_dir, force_refresh=force_refresh
            )
            if (answered := q.answer_date_only) is not None
            and start_date <= answered <= end_date
        )

    paths = convert_questions_to_xml(questions, output_dir, verbose=verbose)
    if verbose:
        print(
            f"Wrote {len(questions)} answers to {len(paths)} XML files in {output_dir}"
        )
    return len(paths)


@app.command()
def convert(
    year: int = typer.Option(
        datetime.date.today().year, help="Year in which questions were answered"
    ),
    force_refresh: bool = typer.Option(False, help="Re-download cached data"),
    verbose: bool = typer.Option(False, help="Print verbose output"),
) -> None:
    """
    Download written questions for a single year and convert to TWFY XML.
    """
    convert_range(
        datetime.date(year, 1, 1), datetime.date(year, 12, 31), force_refresh, verbose
    )


@app.command()
def convert_all(
    force_refresh: bool = typer.Option(False, help="Re-download cached data"),
    verbose: bool = typer.Option(False, help="Print verbose output"),
) -> None:
    """
    Download and convert written questions for all years (2011 to current).
    """
    convert_range(
        datetime.date(FIRST_YEAR, 1, 1), datetime.date.today(), force_refresh, verbose
    )


@app.command()
def update(
    force_refresh: bool = typer.Option(
        True, help="Re-download cached data for affected years"
    ),
    verbose: bool = typer.Option(False, help="Print verbose output"),
) -> None:
    """
    Update the current answer year and, before April, the previous year too.
    """
    today = datetime.date.today()
    start_year = today.year - 1 if today.month < 4 else today.year
    convert_range(datetime.date(start_year, 1, 1), today, force_refresh, verbose)


@app.command()
def convert_date_range(
    start_date: str = typer.Option(..., help="Start date in YYYY-MM-DD format"),
    end_date: str = typer.Option(..., help="End date in YYYY-MM-DD format"),
    force_refresh: bool = typer.Option(False, help="Re-download cached data"),
    verbose: bool = typer.Option(False, help="Print verbose output"),
) -> None:
    """
    Download and convert written questions for a specific date range.

    This command fetches questions from all years that might contain answers
    within the specified date range, then filters by answer date.
    """
    try:
        start = datetime.date.fromisoformat(start_date)
        end = datetime.date.fromisoformat(end_date)
    except ValueError as e:
        typer.echo(f"Error parsing dates: {e}", err=True)
        raise typer.Exit(1) from e

    if start > end:
        typer.echo("Start date must be before or equal to end date", err=True)
        raise typer.Exit(1)

    convert_range(start, end, force_refresh=force_refresh, verbose=verbose)


def main() -> None:
    app()


if __name__ == "__main__":
    main()
