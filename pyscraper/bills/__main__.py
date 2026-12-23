from __future__ import annotations

from pathlib import Path

import httpx
import typer

from pyscraper.regmem.funcs import parldata_path

from . import pipeline
from .models import Chamber

app = typer.Typer(pretty_exceptions_enable=False)
BILLS_PATH = parldata_path / "scrapedjson" / "bills"


@app.command()
def update(
    chamber: Chamber | None = None, quiet: bool = False, output: Path = BILLS_PATH
) -> None:
    """
    Refresh both parliaments or combine one refresh with the other cached source.
    """
    with httpx.Client(timeout=60) as client:
        count = pipeline.update(output, client, chamber)
    if not quiet:
        typer.echo(f"Published {count} bills to {output / 'bills.parquet'}")


@app.command()
def parquet(output: Path = BILLS_PATH) -> None:
    """
    Rebuild the lookup from both cached JSON files without network access.
    """
    count = pipeline.rebuild_parquet(output)
    typer.echo(f"Published {count} bills to {output / 'bills.parquet'}")


if __name__ == "__main__":
    app()
