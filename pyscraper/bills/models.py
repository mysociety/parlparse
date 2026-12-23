from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class Chamber(StrEnum):
    UK = "uk"
    SCOTLAND = "scotland"


class Bill(BaseModel):
    chamber: Chamber
    id: int
    title: str = Field(min_length=1)
    url: str
    last_update: datetime | None
