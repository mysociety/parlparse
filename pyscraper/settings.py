from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def get_higher_path(folder_name: str, alt_names: tuple[str, ...] = ()) -> Path:
    current_level = Path.cwd()
    names_to_check = (folder_name, *alt_names)
    allowed_levels = 3
    for _ in range(allowed_levels):
        for name in names_to_check:
            if (current_level / name).exists():
                return current_level / name
        current_level = current_level.parent
    return Path.home() / folder_name


class Settings(BaseSettings):
    bluesky_username: str | None = Field(
        default=None, validation_alias="BLUESKY_USERNAME"
    )
    bluesky_app_password: str | None = Field(
        default=None, validation_alias="BLUESKY_APP_PASSWORD"
    )
    hf_token: str | None = Field(default=None, validation_alias="HUGGINGFACE_TOKEN")
    hf_inference_endpoint: str | None = Field(
        default=None, validation_alias="HUGGINGFACE_INFERENCE_ENDPOINT"
    )
    parldata_path: Path = Field(
        default_factory=lambda: get_higher_path("parldata", alt_names=("pwdata",))
    )
    memberdata_path: Path = Field(default_factory=lambda: get_higher_path("members"))

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


settings = Settings(_env_file=".env", _env_file_encoding="utf-8")  # type: ignore
