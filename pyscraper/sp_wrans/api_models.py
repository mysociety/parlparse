from __future__ import annotations

import datetime
import re

from pydantic import AliasGenerator, BaseModel, ConfigDict
from pydantic.alias_generators import to_pascal as base_pascal


def to_pascal(name: str) -> str:
    first_round = base_pascal(name)
    return first_round.replace("Id", "ID").replace("Msp", "MSP")


convert_config = ConfigDict(
    alias_generator=AliasGenerator(validation_alias=to_pascal), extra="forbid"
)


class SPQuestion(BaseModel):
    """
    Model for a question from the Scottish Parliament
    motionsquestionsanswersquestions API.
    """

    model_config = convert_config

    unique_id: int
    event_id: str
    event_type_id: int
    event_sub_type_id: int
    msp_id: int
    party: str
    region_id: int | None = None
    constituency_id: int | None = None
    approved_date: datetime.datetime | None = None
    submission_date_time: datetime.datetime | None = None
    title: str
    item_text: str
    answer_text: str | None = None
    answer_date: datetime.datetime | None = None
    answer_status_id: int | None = None
    expected_answer_date: datetime.datetime | None = None
    meeting_date: datetime.datetime | None = None
    answered_by_msp: str | None = None
    on_behalf_of: str | None = None
    considered_for_members_business: bool | None = False
    cross_party_support: bool | None = False
    registered_interest: bool | None = False

    @property
    def is_written(self) -> bool:
        """
        Written questions have EventIDs starting with S<n>W.
        """
        return re.match(r"S\d+W", self.event_id) is not None

    @property
    def is_answered(self) -> bool:
        return self.answer_date is not None and bool(self.answer_text)

    @property
    def answer_date_only(self) -> datetime.date | None:
        if self.answer_date:
            return self.answer_date.date()
        return None
