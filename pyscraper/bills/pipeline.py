from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import pandas as pd

from .models import Chamber
from .scotland import ScottishBills
from .uk import UKBills


def write_parquet(path: Path, uk: UKBills, scotland: ScottishBills) -> int:
    if not uk:
        raise ValueError("Empty UK bill dataset")
    bills = [bill.to_bill() for bill in uk] + scotland.to_bills()
    frame = pd.DataFrame([bill.model_dump() for bill in bills])
    if frame.duplicated(["chamber", "id"]).any():
        raise ValueError("Duplicate bill ID within a chamber")
    # Votes keeps the first match when several bills have the same title.
    frame.sort_values("last_update", ascending=False, kind="stable", inplace=True)
    frame.to_parquet(path, index=False)
    return len(bills)


def update(
    directory: Path, client: httpx.Client, chamber: Chamber | None = None
) -> int:
    """
    Stage the files together and replace the public lookup only after validation.
    """
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=directory) as tmp:
        staging = Path(tmp)
        if chamber == Chamber.SCOTLAND:
            uk = UKBills.model_validate_json((directory / "uk.json").read_bytes())
        else:
            uk = UKBills.download(client)
            (staging / "uk.json").write_text(uk.model_dump_json())

        if chamber == Chamber.UK:
            scotland = ScottishBills.model_validate_json(
                (directory / "scotland.json").read_bytes()
            )
        else:
            scotland = ScottishBills.download(client)
            (staging / "scotland.json").write_text(scotland.model_dump_json())

        parquet = staging / "bills.parquet"
        count = write_parquet(parquet, uk, scotland)
        for source in staging.glob("*.json"):
            source.replace(directory / source.name)
        parquet.replace(directory / parquet.name)
    return count


def rebuild_parquet(directory: Path) -> int:
    uk = UKBills.model_validate_json((directory / "uk.json").read_bytes())
    scotland = ScottishBills.model_validate_json(
        (directory / "scotland.json").read_bytes()
    )
    with TemporaryDirectory(dir=directory) as tmp:
        parquet = Path(tmp) / "bills.parquet"
        count = write_parquet(parquet, uk, scotland)
        parquet.replace(directory / parquet.name)
    return count
