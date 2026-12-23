from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Self

import httpx
from pydantic import BaseModel, Field, TypeAdapter

from .http import fetch
from .models import Bill, Chamber


class ScottishBill(BaseModel, extra="allow"):
    ID: int
    FullName: str

    @property
    def slug(self) -> str:
        name = "".join(c for c in self.FullName if c.isalnum() or c.isspace())
        return name.strip().replace(" ", "-").lower()


class Stage(BaseModel, extra="allow"):
    BillID: int
    StageDate: datetime | None


class Session(BaseModel, extra="allow"):
    ShortName: str
    StartDate: datetime
    EndDate: datetime | None = None


class ScottishBills(BaseModel):
    bills: list[ScottishBill] = Field(min_length=1)
    stages: list[Stage] = Field(min_length=1)
    sessions: list[Session] = Field(min_length=1)

    @classmethod
    def download(cls, client: httpx.Client) -> Self:
        url = "https://data.parliament.scot/api"
        return cls(
            bills=TypeAdapter(list[ScottishBill]).validate_json(
                fetch(client, f"{url}/bills/json")
            ),
            stages=TypeAdapter(list[Stage]).validate_json(
                fetch(client, f"{url}/billstages/json")
            ),
            sessions=TypeAdapter(list[Session]).validate_json(
                fetch(client, f"{url}/sessions/json")
            ),
        )

    def session_for_date(self, first_stage: datetime | None) -> Session:
        if first_stage is None:
            return max(self.sessions, key=lambda session: session.StartDate)
        for session in self.sessions:
            if session.StartDate <= first_stage and (
                session.EndDate is None or first_stage <= session.EndDate
            ):
                return session
        raise ValueError(f"No Scottish session for first stage on {first_stage}")

    def to_bills(self) -> list[Bill]:
        dates: defaultdict[int, list[datetime]] = defaultdict(list)
        for stage in self.stages:
            # The API also uses 0001-01-01 for undated stages.
            if stage.StageDate not in (None, datetime.min):
                dates[stage.BillID].append(stage.StageDate)

        result = []
        for bill in self.bills:
            stages = dates[bill.ID]
            session = self.session_for_date(min(stages, default=None))
            result.append(
                Bill(
                    chamber=Chamber.SCOTLAND,
                    id=bill.ID,
                    title=bill.FullName,
                    url=f"https://www.parliament.scot/bills-and-laws/bills/{session.ShortName}/{bill.slug}",
                    last_update=max(stages, default=None),
                )
            )
        return result
