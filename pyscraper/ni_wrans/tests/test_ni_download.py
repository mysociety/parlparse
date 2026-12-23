from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

import httpx
import pytest

from pyscraper.ni_wrans.download import DateRange, WrittenAnswer, cached_days, download

DAY = date(2024, 6, 4)
PERIOD = DateRange(DAY, DAY)


def test_months() -> None:
    assert list(DateRange(date(2024, 2, 28), date(2024, 3, 1)).months()) == [
        DateRange(date(2024, 2, 28), date(2024, 2, 29)),
        DateRange(date(2024, 3, 1), date(2024, 3, 1)),
    ]
    with pytest.raises(ValueError):
        list(DateRange(DAY, date(2024, 6, 3)).months())


def test_envelope(answer: WrittenAnswer) -> None:
    row = answer.model_dump(mode="json", by_alias=True)
    for value in (row, [row]):
        raw = json.dumps({"QuestionsList": {"Question": value}}).encode()
        assert PERIOD.parse(raw) == [answer]
        with pytest.raises(ValueError, match="outside"):
            DateRange(date(2024, 6, 3), date(2024, 6, 3)).parse(raw)
    assert not PERIOD.parse(b'{"QuestionsList":null}')


def test_invalid_refresh_keeps_cache(tmp_path: Path) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert (
            request.url.params["startdate"]
            == request.url.params["enddate"]
            == "2024/06/04"
        )
        return httpx.Response(200, json={"Error": "timeout"})

    path = tmp_path / "2024-06-04_2024-06-04.json"
    path.write_bytes(b'{"QuestionsList":null}')
    with (
        httpx.Client(transport=httpx.MockTransport(respond)) as client,
        pytest.raises(ValueError),
    ):
        download(client, tmp_path, PERIOD, refresh=True)
    assert path.read_bytes() == b'{"QuestionsList":null}'


def test_latest_snapshot_wins(tmp_path: Path, answer: WrittenAnswer) -> None:
    older = tmp_path / "2024-06-03_2024-06-04.json"
    older.write_text(
        json.dumps(
            {
                "QuestionsList": {
                    "Question": [answer.model_dump(mode="json", by_alias=True)]
                }
            }
        )
    )
    os.utime(older, (1, 1))
    (tmp_path / "2024-06-04_2024-06-04.json").write_text('{"QuestionsList":null}')
    days = list(cached_days(tmp_path, PERIOD))
    assert len(days) == 1 and days[0].day == DAY and not days[0].rows
