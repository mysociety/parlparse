from __future__ import annotations

from pathlib import Path

import httpx
import pandas as pd
import pytest

from pyscraper.bills.models import Chamber
from pyscraper.bills.pipeline import rebuild_parquet, update
from pyscraper.bills.uk import UKBills


def parliament(request: httpx.Request) -> httpx.Response:
    if request.url.host == "bills-api.parliament.uk":
        assert request.url.params["Take"] == "100"
        skip = int(request.url.params["Skip"])
        assert skip in (0, 1)
        return httpx.Response(
            200,
            json={
                "totalResults": 2,
                "items": [
                    {
                        "billId": skip + 1,
                        "shortTitle": "Finance Bill",
                        "lastUpdate": f"202{skip}-05-01T00:00:00",
                    }
                ],
            },
        )
    assert request.url.host == "data.parliament.scot"
    return httpx.Response(
        200,
        json={
            "/api/bills/json": [
                {"ID": 1, "FullName": "Housing (Scotland) Bill"},
                {"ID": 2, "FullName": "Undated Bill"},
            ],
            "/api/billstages/json": [
                {"BillID": 1, "StageDate": "2022-01-02"},
                {"BillID": 1, "StageDate": "0001-01-01T00:00:00"},
                {"BillID": 1, "StageDate": "2020-01-02"},
                {"BillID": 2, "StageDate": None},
            ],
            "/api/sessions/json": [
                {"ShortName": "S6", "StartDate": "2021-05-01"},
                {"ShortName": "S5", "StartDate": "2016-05-01", "EndDate": "2021-04-01"},
            ],
        }[request.url.path],
    )


@pytest.fixture
def snapshot(tmp_path: Path) -> Path:
    with httpx.Client(transport=httpx.MockTransport(parliament)) as client:
        assert update(tmp_path, client) == 4
    return tmp_path


def test_export_and_offline_rebuild(snapshot: Path) -> None:
    path = snapshot / "bills.parquet"
    frame = pd.read_parquet(path)
    assert list(frame) == ["chamber", "id", "title", "url", "last_update"]
    assert frame.chamber.tolist() == ["scotland", "uk", "uk", "scotland"]
    assert frame.id.tolist() == [1, 2, 1, 2]
    assert frame.title[0] == "Housing (Scotland) Bill"
    assert frame.url[0].endswith("/S5/housing-scotland-bill")
    assert frame.last_update[0] == pd.Timestamp("2022-01-02")
    assert frame.url[1] == "https://bills.parliament.uk/bills/2"
    assert frame.url[3].endswith("/S6/undated-bill")
    assert pd.isna(frame.last_update[3])
    path.unlink()
    assert rebuild_parquet(snapshot) == 4
    pd.testing.assert_frame_equal(frame, pd.read_parquet(path))


@pytest.mark.parametrize("chamber", list(Chamber))
def test_single_chamber(snapshot: Path, chamber: Chamber) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert (request.url.host == "data.parliament.scot") == (
            chamber == Chamber.SCOTLAND
        )
        return parliament(request)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert update(snapshot, client, chamber) == 4


@pytest.mark.parametrize("failure", ["empty", "duplicate", "missing"])
def test_failed_refresh_preserves_snapshot(snapshot: Path, failure: str) -> None:
    before = {path.name: path.read_bytes() for path in snapshot.iterdir()}

    def handler(request: httpx.Request) -> httpx.Response:
        if failure == "missing" and request.url.path == "/api/bills/json":
            return httpx.Response(404)
        if request.url.params.get("Skip") == "1":
            if failure == "empty":
                return httpx.Response(200, json={"totalResults": 2, "items": []})
            if failure == "duplicate":
                data = parliament(request).json()
                data["items"][0]["billId"] = 1
                return httpx.Response(200, json=data)
        return parliament(request)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises((ValueError, httpx.HTTPStatusError)):
            update(snapshot, client)
    assert {path.name: path.read_bytes() for path in snapshot.iterdir()} == before


def test_transient_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("pyscraper.bills.http.sleep", lambda seconds: None)
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(503)
        return parliament(request)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert len(UKBills.download(client)) == 2
    assert attempts == 3
