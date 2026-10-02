"""Data keys are wrapped under the master key and bound to their user (ADR-0009)."""

import base64
import copy
import pickle
import uuid

import pytest

from raindeer.security.keys import (
    DataKey,
    EnvKeyProvider,
    KeyProvider,
    UnknownKeyVersionError,
    UnwrapError,
    WrappedDataKey,
    decode_master_key,
    generate_data_key,
)

MASTER_KEY = bytes(range(32))
OTHER_MASTER_KEY = bytes(range(1, 33))
USER_A = uuid.UUID("01900000-0000-7000-8000-00000000000a")
USER_B = uuid.UUID("01900000-0000-7000-8000-00000000000b")


def flip_bit(data: bytes, index: int) -> bytes:
    return data[:index] + bytes([data[index] ^ 0x01]) + data[index + 1 :]


def test_round_trip_through_the_key_provider_protocol() -> None:
    # The annotation makes mypy check that EnvKeyProvider satisfies the Protocol.
    provider: KeyProvider = EnvKeyProvider(MASTER_KEY)
    dek = generate_data_key()
    wrapped, key_version = provider.wrap(dek, USER_A)
    assert provider.unwrap(wrapped, key_version, USER_A) == dek


def test_data_key_refuses_pickle_and_copy() -> None:
    dek = generate_data_key()
    with pytest.raises(TypeError):
        pickle.dumps(dek)
    with pytest.raises(TypeError):
        copy.copy(dek)
    with pytest.raises(TypeError):
        copy.deepcopy(dek)


def test_generated_data_keys_are_32_random_bytes() -> None:
    keys = [generate_data_key() for _ in range(100)]
    assert all(len(key.get_secret_value()) == 32 for key in keys)
    assert len({key.get_secret_value() for key in keys}) == 100


def test_data_key_rejects_wrong_length() -> None:
    with pytest.raises(ValueError):
        DataKey(b"\x00" * 31)
    with pytest.raises(ValueError):
        DataKey(b"\x00" * 33)


def test_wrap_unwrap_round_trip() -> None:
    provider = EnvKeyProvider(MASTER_KEY)
    dek = generate_data_key()

    wrapped = provider.wrap(dek, USER_A)

    assert isinstance(wrapped, WrappedDataKey)
    assert wrapped.key_version == 1
    assert dek.get_secret_value() not in wrapped.wrapped
    assert provider.unwrap(wrapped.wrapped, wrapped.key_version, USER_A) == dek


def test_wrapping_twice_uses_a_fresh_nonce() -> None:
    provider = EnvKeyProvider(MASTER_KEY)
    dek = generate_data_key()
    assert provider.wrap(dek, USER_A).wrapped != provider.wrap(dek, USER_A).wrapped


def test_unwrap_for_another_user_raises() -> None:
    provider = EnvKeyProvider(MASTER_KEY)
    wrapped = provider.wrap(generate_data_key(), USER_A)
    with pytest.raises(UnwrapError):
        provider.unwrap(wrapped.wrapped, wrapped.key_version, USER_B)


def test_unwrap_under_another_master_key_raises() -> None:
    wrapped = EnvKeyProvider(MASTER_KEY).wrap(generate_data_key(), USER_A)
    with pytest.raises(UnwrapError):
        EnvKeyProvider(OTHER_MASTER_KEY).unwrap(wrapped.wrapped, wrapped.key_version, USER_A)


def test_unwrap_of_tampered_or_truncated_key_raises() -> None:
    provider = EnvKeyProvider(MASTER_KEY)
    wrapped = provider.wrap(generate_data_key(), USER_A)
    for index in range(len(wrapped.wrapped)):
        with pytest.raises(UnwrapError):
            provider.unwrap(flip_bit(wrapped.wrapped, index), 1, USER_A)
    with pytest.raises(UnwrapError):
        provider.unwrap(wrapped.wrapped[:-1], 1, USER_A)


def test_unwrap_with_unknown_key_version_raises() -> None:
    provider = EnvKeyProvider(MASTER_KEY)
    wrapped = provider.wrap(generate_data_key(), USER_A)
    with pytest.raises(UnknownKeyVersionError):
        provider.unwrap(wrapped.wrapped, 2, USER_A)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "not base64!",
        base64.b64encode(b"\x00" * 31).decode(),
        base64.b64encode(b"\x00" * 33).decode(),
        base64.urlsafe_b64encode(b"\xff" * 32).decode(),  # URL-safe alphabet is not accepted
        "ä" * 44,
    ],
)
def test_decode_master_key_rejects_bad_values_without_echoing_them(text: str) -> None:
    with pytest.raises(ValueError) as error:
        decode_master_key(text)
    message = str(error.value)
    assert "32 bytes" in message
    if text:
        assert text not in message


def test_decode_master_key_accepts_standard_base64_of_32_bytes() -> None:
    assert decode_master_key(base64.b64encode(MASTER_KEY).decode()) == MASTER_KEY


def test_env_provider_rejects_wrong_length_master_key() -> None:
    with pytest.raises(ValueError):
        EnvKeyProvider(MASTER_KEY[:31])


def key_renderings(material: bytes) -> list[str]:
    return [
        material.hex(),
        base64.b64encode(material).decode(),
        repr(material),
        str(list(material)),
    ]


def test_repr_and_str_contain_no_key_material() -> None:
    dek = generate_data_key()
    provider = EnvKeyProvider(MASTER_KEY)
    for obj, material in ((dek, dek.get_secret_value()), (provider, MASTER_KEY)):
        for text in (repr(obj), str(obj), f"{obj}", f"{obj!r}"):
            for rendering in key_renderings(material):
                assert rendering not in text
