from __future__ import annotations

from datetime import datetime
from typing import Self

import httpx
from pydantic import BaseModel, Field
from pydantic_store import ListModel

from .http import fetch
from .models import Bill, Chamber


class UKBill(BaseModel, extra="allow"):
    billId: int
    shortTitle: str
    lastUpdate: datetime

    def to_bill(self) -> Bill:
        return Bill(
            chamber=Chamber.UK,
            id=self.billId,
            title=self.shortTitle,
            url=f"https://bills.parliament.uk/bills/{self.billId}",
            last_update=self.lastUpdate,
        )


class Page(BaseModel):
    totalResults: int = Field(gt=0)
    items: list[UKBill] = Field(min_length=1)


class UKBills(ListModel[UKBill]):
    @classmethod
    def download(cls, client: httpx.Client) -> Self:
        """
        Fetch a complete snapshot, rejecting changes in size during pagination.
        """
        url = "https://bills-api.parliament.uk/api/v1/Bills"
        bills = cls()
        total = None
        while total is None or len(bills) < total:
            page = Page.model_validate_json(
                fetch(client, f"{url}?Skip={len(bills)}&Take=100")
            )
            if total is None:
                total = page.totalResults
            if total != page.totalResults or len(bills) + len(page.items) > total:
                raise ValueError("Inconsistent UK bill count during pagination")
            bills.extend(page.items)
        return bills
