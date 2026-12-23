"""
Lightweight configuration model, loaded once from the repo's config.json.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

from pydantic import ConfigDict
from pydantic_store import BaseModel


class Config(BaseModel):
    """
    Settings for the scraper, loaded from config.json.

    Includes the office map used to resolve "asked of" labels to canonical
    post names, and the string clean-ups applied to names scraped from the
    London Assembly website before they are matched against the Popolo
    membership data.
    """

    model_config = ConfigDict(extra="forbid")

    xml_file_prefix: str
    assembly_domain: str
    public_whip_question_id_prefix: str
    office_map: dict[str, str]
    name_regex_to_strip: list[str]
    name_corrections: dict[str, str]


@cache
def get_config() -> Config:
    """
    Load and cache the configuration file.
    """
    config_path = Path(__file__).parent / "config.json"
    return Config.from_file(config_path)
