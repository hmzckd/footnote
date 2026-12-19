from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["debug", "info", "warning", "error"]


class DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FOOTNOTE_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://footnote:footnote@127.0.0.1:5460/footnote"


class Settings(DatabaseSettings):
    host: str = "127.0.0.1"
    port: int = Field(default=8710, ge=1, le=65535)
    log_level: LogLevel = "info"

    admin_key: SecretStr | None = Field(default=None, min_length=16)

    max_upload_bytes: int = Field(default=20 * 1024 * 1024, ge=1)
