"""Application settings, read from RAINDEER_* environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from raindeer.security.keys import decode_master_key

# Record-and-replay modes of the model gateway transport (ADR-0013, `raindeer.llm.replay`).
LlmReplayMode = Literal["live", "record", "replay"]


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
    # Keycloak realm (ADR-0010). The issuer is optional here for the same reason as the master
    # key; the API refuses to start without it (`TokenValidator.from_settings`).
    oidc_issuer: str | None = None
    oidc_audience: str = "raindeer-api"
    # Only needed where the issuer URL isn't reachable, e.g. from a container; tokens must
    # still carry `oidc_issuer`. Defaults to Keycloak's certs endpoint under the issuer.
    oidc_jwks_url: str | None = None
    # LiteLLM gateway (ADR-0012, ADR-0013), without `/v1`. Both optional here so the API and
    # migrations start without them; `LlmClient.from_settings` refuses to build without them.
    llm_base_url: str | None = None
    llm_api_key: SecretStr | None = None
    # Seconds. Local models on Unraid answer slowly, so the read timeout is generous.
    llm_connect_timeout_seconds: float = 5.0
    llm_timeout_seconds: float = 120.0
    # Retries of an unavailable model (connection error, timeout, 408, 429, 5xx); the backoff
    # doubles from this base on each retry.
    llm_max_retries: int = Field(default=2, ge=0)
    llm_retry_backoff_seconds: float = 1.0
    # Live by default, so a forgotten setting can't fake model answers in the running app.
    # Tests force replay (tests/conftest.py).
    llm_replay_mode: LlmReplayMode = "live"

    @field_validator(
        "master_key", "oidc_issuer", "oidc_jwks_url", "llm_base_url", "llm_api_key", mode="before"
    )
    @classmethod
    def _empty_is_unset(cls, value: object) -> object:
        # `RAINDEER_MASTER_KEY=` with no value, as in .env.example, means not set.
        return None if value == "" else value

    @field_validator("oidc_issuer")
    @classmethod
    def _issuer_without_trailing_slash(cls, value: str | None) -> str | None:
        # Compared exactly with the token's `iss`, which Keycloak writes without one.
        if value is not None and value.endswith("/"):
            raise ValueError("must not end with a trailing slash")
        return value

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
