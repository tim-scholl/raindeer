"""Application settings, read from RAINDEER_* environment variables."""

import ipaddress
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal, Self
from urllib.parse import urlsplit

from pydantic import AwareDatetime, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES, Alias
from raindeer.security.keys import decode_master_key

# Record-and-replay modes of the model gateway transport (ADR-0013, `raindeer.llm.replay`).
LlmReplayMode = Literal["live", "record", "replay"]

# How intake turns image pages into text (ADR-0015, `raindeer.intake.ocr`).
IntakeOcr = Literal["hosted", "vision"]
# How intake extracts a document with image pages (ADR-0015, `raindeer.intake.paths`).
IntakeImagePath = Literal["ocr", "vision"]

# The Langfuse service in infra/compose/docker-compose.yml, as other containers reach it.
LANGFUSE_COMPOSE_SERVICE = "langfuse-web"


def is_local_langfuse_host(url: str) -> bool:
    """True for an http(s) URL on this machine: `localhost`, a loopback address, or the compose
    service name. Traces with prompt text may only go there (ADR-0014)."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
    except ValueError:  # e.g. an unclosed IPv6 bracket
        return False
    if parts.scheme not in ("http", "https") or not host:
        return False
    if host in ("localhost", LANGFUSE_COMPOSE_SERVICE):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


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
    # In replay mode, a client built from settings answers from every cassette under this
    # directory, the worker's intake included (ADR-0027). Only in replay mode, or in record mode
    # with `llm_agent_cassettes` (intake keeps replaying from it).
    llm_cassettes: Path | None = None
    # The demo's agent cassettes (ADR-0027, amendment 2026-11-08). In record mode the API and the
    # worker record their agents' calls here, each process to its own cassette; in replay mode
    # they are replayed with `llm_cassettes`. Only with the fixed clock.
    llm_agent_cassettes: Path | None = None
    # Prompt and response text in traces (ADR-0014). Off by default; only with a local Langfuse.
    llm_trace_content: bool = False
    # Aliases whose provider is external (ADR-0017), comma-separated. Text to one of them must be
    # redacted or public, and images or documents are refused, unless the alias is approved
    # (`APPROVED_EXTERNAL_ALIASES`). Empty means none. Default: every alias, as the development
    # and showcase mappings are hosted (ADR-0022).
    llm_external_aliases: Annotated[frozenset[Alias], NoDecode] = DEFAULT_EXTERNAL_ALIASES
    # Declares that this instance holds only synthetic data (ADR-0017): images and documents may
    # then go to any external alias. Off by default.
    synthetic_data_only: bool = False
    # The demo clock (ADR-0027): the API and the worker take this instant as "now", and time
    # doesn't move. Only with synthetic data.
    fixed_now: AwareDatetime | None = None
    # OCR for image pages (ADR-0015): `hosted` sends them to the OCR alias, `vision` has the
    # vision alias transcribe them. Default confirmed by the extraction eval (owner, 2026-10-16).
    intake_ocr: IntakeOcr = "hosted"
    # Extraction of a document with image pages (task 3.9): `ocr` extracts from its OCR text,
    # `vision` has the vision alias read the page images and grounds the answer on the OCR text.
    # Default confirmed by the extraction eval (owner, 2026-10-16).
    intake_image_path: IntakeImagePath = "ocr"
    # Object storage for document files (ADR-0007, ADR-0015). Optional here so migrations and the
    # API start without them; `S3DocumentStore.from_settings` refuses to build without them.
    s3_endpoint: str | None = None
    s3_access_key: SecretStr | None = None
    s3_secret_key: SecretStr | None = None
    # Created by infra/compose/seaweedfs/entrypoint.sh.
    s3_bucket: str = "documents"
    # Raw Finlex XML of the legal corpus (ADR-0020); public data, not encrypted. Also created by
    # the entrypoint.
    s3_corpus_bucket: str = "corpus"
    # SeaweedFS ignores the region, but boto3 needs one to sign requests.
    s3_region: str = "us-east-1"
    # Reminder email over SMTP (ADR-0019): Mailpit in dev. TLS and authentication wait for a real
    # provider (staging).
    smtp_host: str = "localhost"
    smtp_port: int = Field(default=1025, ge=1, le=65535)
    smtp_from: str = "rAIndeer <noreply@raindeer.invalid>"
    # The link in reminder emails.
    app_url: str = "http://localhost:3100"
    # Confidential realm client whose service account reads users' email addresses (ADR-0019).
    # Only the worker uses the secret. In dev the API reads the same infra/compose/.env, so its
    # process has the variable too; the worker gets its own environment at staging. The Keycloak
    # URL and realm come from `oidc_issuer`.
    notifier_client_id: str = "raindeer-notifier"
    notifier_client_secret: SecretStr | None = None
    # Finlex open data requires a `User-Agent` (ADR-0020). Optional here; `FinlexClient` refuses
    # to build without it.
    finlex_user_agent: str | None = None
    # Langfuse (ADR-0014): the same variables LiteLLM reads, so without the RAINDEER_ prefix.
    # Empty keys mean no tracing.
    langfuse_host: str | None = Field(default=None, validation_alias="LANGFUSE_HOST")
    langfuse_public_key: SecretStr | None = Field(
        default=None, validation_alias="LANGFUSE_PUBLIC_KEY"
    )
    langfuse_secret_key: SecretStr | None = Field(
        default=None, validation_alias="LANGFUSE_SECRET_KEY"
    )

    @field_validator(
        "master_key",
        "oidc_issuer",
        "oidc_jwks_url",
        "llm_base_url",
        "llm_api_key",
        "s3_endpoint",
        "s3_access_key",
        "s3_secret_key",
        "notifier_client_secret",
        "finlex_user_agent",
        "langfuse_host",
        "langfuse_public_key",
        "langfuse_secret_key",
        "llm_cassettes",
        "llm_agent_cassettes",
        "fixed_now",
        mode="before",
    )
    @classmethod
    def _empty_is_unset(cls, value: object) -> object:
        # `RAINDEER_MASTER_KEY=` with no value, as in .env.example, means not set.
        return None if value == "" else value

    @field_validator("llm_external_aliases", mode="before")
    @classmethod
    def _comma_separated_aliases(cls, value: object) -> object:
        if isinstance(value, str):
            return frozenset(part.strip() for part in value.split(",") if part.strip())
        return value

    @field_validator("oidc_issuer")
    @classmethod
    def _issuer_without_trailing_slash(cls, value: str | None) -> str | None:
        # Compared exactly with the token's `iss`, which Keycloak writes without one.
        if value is not None and value.endswith("/"):
            raise ValueError("must not end with a trailing slash")
        return value

    @field_validator("langfuse_host")
    @classmethod
    def _langfuse_host_is_an_http_url(cls, value: str | None) -> str | None:
        # The SDK treats an empty or odd base URL as unset and falls back to Langfuse Cloud.
        if value is None:
            return None
        value = value.rstrip("/")
        try:
            parts = urlsplit(value)
            valid = parts.scheme in ("http", "https") and bool(parts.hostname)
        except ValueError:  # e.g. an unclosed IPv6 bracket
            valid = False
        if not valid:
            raise ValueError("must be an http(s) URL with a host, e.g. http://localhost:3000")
        return value

    @model_validator(mode="after")
    def _langfuse_tracing_is_complete_and_local(self) -> Self:
        keys = (self.langfuse_public_key, self.langfuse_secret_key)
        if any(key is None for key in keys) and any(key is not None for key in keys):
            raise ValueError("set both LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY, or neither")
        # The SDK's own fallback for a missing host is Langfuse Cloud.
        if keys[0] is not None and self.langfuse_host is None:
            raise ValueError("LANGFUSE_HOST must be set when the Langfuse keys are")
        if (
            self.llm_trace_content
            and self.langfuse_host is not None
            and not is_local_langfuse_host(self.langfuse_host)
        ):
            raise ValueError(
                "RAINDEER_LLM_TRACE_CONTENT needs a local LANGFUSE_HOST (localhost, a loopback "
                f"address or {LANGFUSE_COMPOSE_SERVICE}); traces would carry prompt text off "
                "this machine (ADR-0014)"
            )
        return self

    @model_validator(mode="after")
    def _demo_settings_only_in_demo(self) -> Self:
        # Startup check of ADR-0027: a frozen clock would misdate real users' deadlines.
        if self.fixed_now is not None and not self.synthetic_data_only:
            raise ValueError(
                "RAINDEER_FIXED_NOW needs RAINDEER_SYNTHETIC_DATA_ONLY=true (ADR-0027)"
            )
        records_agents = self.llm_agent_cassettes is not None and self.llm_replay_mode == "record"
        if (
            self.llm_cassettes is not None
            and self.llm_replay_mode != "replay"
            and not records_agents
        ):
            raise ValueError(
                "RAINDEER_LLM_CASSETTES needs RAINDEER_LLM_REPLAY_MODE=replay, or record with "
                "RAINDEER_LLM_AGENT_CASSETTES"
            )
        if self.llm_agent_cassettes is not None:
            # Recorded on the demo instant, they answer only the demo (amendment 2026-11-08).
            if self.fixed_now is None:
                raise ValueError(
                    "RAINDEER_LLM_AGENT_CASSETTES needs RAINDEER_FIXED_NOW and "
                    "RAINDEER_SYNTHETIC_DATA_ONLY=true (ADR-0027)"
                )
            if self.llm_replay_mode == "live":
                raise ValueError(
                    "RAINDEER_LLM_AGENT_CASSETTES needs RAINDEER_LLM_REPLAY_MODE=replay or record"
                )
            if records_agents and self.llm_cassettes is None:
                raise ValueError(
                    "recording the agents needs RAINDEER_LLM_CASSETTES: intake replays from it "
                    "and never calls the gateway (ADR-0027)"
                )
        return self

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
