"""Application settings, read from RAINDEER_* environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from raindeer.security.keys import decode_master_key


class Settings(BaseSettings):
    """Settings shared by the API, the worker and migrations.

    The environment holds a driverless URL (`postgresql://…`); SQLAlchemy and Procrastinate
    both use psycopg 3 and get their own form of it from the properties below.
    """

    # Validation errors would otherwise echo the input, password included.
    model_config = SettingsConfigDict(env_prefix="RAINDEER_", hide_input_in_errors=True)

    database_url: SecretStr
    # Seconds; keeps GET /health from hanging when Postgres is unreachable.
    database_connect_timeout: int = 2
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    # Envelope encryption master key (ADR-0009). Optional here so migrations run without it;
    # the API refuses to start without it (`EnvKeyProvider.from_settings` in `create_app`).
    master_key: SecretStr | None = None

    @field_validator("master_key", mode="before")
    @classmethod
    def _empty_master_key_is_unset(cls, value: object) -> object:
        # `RAINDEER_MASTER_KEY=` with no value, as in .env.example, means not set.
        return None if value == "" else value

    @field_validator("master_key")
    @classmethod
    def _master_key_is_32_bytes(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None:
            decode_master_key(value.get_secret_value())
        return value

    @field_validator("database_url")
    @classmethod
    def _driverless_postgres_url(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith("postgresql://"):
            raise ValueError("must start with postgresql:// (the driver is chosen in code)")
        return value

    @property
    def sqlalchemy_url(self) -> str:
        url = self.database_url.get_secret_value()
        return "postgresql+psycopg://" + url.removeprefix("postgresql://")

    @property
    def psycopg_conninfo(self) -> str:
        return self.database_url.get_secret_value()


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment
