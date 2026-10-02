"""RAINDEER_MASTER_KEY is checked when settings load; the API refuses to start without it."""

import base64

import pytest
from pydantic import ValidationError

from raindeer.api.app import create_app
from raindeer.config import Settings
from raindeer.security.keys import EnvKeyProvider, MasterKeyMissingError

ISSUER = "http://issuer.test/realms/raindeer"
DATABASE_URL = "postgresql://raindeer:unused@127.0.0.1:1/raindeer"
# Fake value, recognisable in any output that leaks it.
SENTINEL_KEY = base64.b64encode(b"SENTINEL-MASTER-KEY-0123456789ab").decode()


@pytest.fixture(autouse=True)
def no_master_key_in_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    # `just test` passes .env through, which may hold the developer's real key.
    monkeypatch.delenv("RAINDEER_MASTER_KEY", raising=False)


def test_valid_master_key_loads_and_stays_hidden() -> None:
    settings = Settings(database_url=DATABASE_URL, master_key=SENTINEL_KEY)
    assert settings.master_key is not None
    assert SENTINEL_KEY not in repr(settings)
    assert SENTINEL_KEY not in str(settings)


def test_missing_or_empty_master_key_is_unset() -> None:
    assert Settings(database_url=DATABASE_URL).master_key is None
    # `RAINDEER_MASTER_KEY=` in .env, as in .env.example, means not set.
    assert Settings(database_url=DATABASE_URL, master_key="").master_key is None


@pytest.mark.parametrize(
    "bad_key",
    [
        SENTINEL_KEY[:-4],  # 30 bytes (a whole quantum shorter)
        base64.b64encode(b"SENTINEL-MASTER-KEY-0123456789abc").decode(),  # 33 bytes
        "SENTINEL not base64",
    ],
)
def test_wrong_master_key_fails_without_echoing_it(bad_key: str) -> None:
    with pytest.raises(ValidationError) as error:
        Settings(database_url=DATABASE_URL, master_key=bad_key)
    message = str(error.value)
    assert "master_key" in message
    assert "SENTINEL" not in message
    assert bad_key not in message


def test_wrong_master_key_from_the_environment_fails_without_echoing_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Startup reads the key from the environment, not from a keyword argument.
    monkeypatch.setenv("RAINDEER_DATABASE_URL", DATABASE_URL)
    monkeypatch.setenv("RAINDEER_MASTER_KEY", SENTINEL_KEY[:-4])
    with pytest.raises(ValidationError) as error:
        Settings()  # type: ignore[call-arg]  # values come from the environment
    assert SENTINEL_KEY[:-4] not in str(error.value)


def test_provider_from_settings_requires_the_master_key() -> None:
    with pytest.raises(MasterKeyMissingError) as error:
        EnvKeyProvider.from_settings(Settings(database_url=DATABASE_URL))
    assert "RAINDEER_MASTER_KEY" in str(error.value)


def test_api_refuses_to_start_without_master_key() -> None:
    with pytest.raises(MasterKeyMissingError):
        create_app(Settings(database_url=DATABASE_URL))


def test_api_holds_a_key_provider_when_master_key_is_set() -> None:
    settings = Settings(database_url=DATABASE_URL, master_key=SENTINEL_KEY, oidc_issuer=ISSUER)
    app = create_app(settings)
    assert isinstance(app.state.key_provider, EnvKeyProvider)
    assert SENTINEL_KEY not in repr(app.state.key_provider)
