"""Field ciphertexts are bound to table, column, row and user; payload hashes to the user's key."""

import base64
import hashlib
import hmac
import uuid

import pytest
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from raindeer.security.crypto import DecryptionError, FieldCipher, event_payload_hash
from raindeer.security.keys import DataKey, generate_data_key

USER_A = uuid.UUID("01900000-0000-7000-8000-00000000000a")
USER_B = uuid.UUID("01900000-0000-7000-8000-00000000000b")
ROW_1 = uuid.UUID("01900000-0000-7000-8000-000000000001")
ROW_2 = uuid.UUID("01900000-0000-7000-8000-000000000002")
PLAINTEXT = b'{"amount_cents":71250,"note":"TEST"}'


@pytest.fixture
def dek() -> DataKey:
    return generate_data_key()


@pytest.fixture
def cipher(dek: DataKey) -> FieldCipher:
    return FieldCipher(dek, USER_A)


def flip_bit(data: bytes, index: int) -> bytes:
    return data[:index] + bytes([data[index] ^ 0x01]) + data[index + 1 :]


def test_round_trip(cipher: FieldCipher) -> None:
    blob = cipher.encrypt("facts", "value", ROW_1, PLAINTEXT)
    assert cipher.decrypt("facts", "value", ROW_1, blob) == PLAINTEXT


def test_empty_plaintext_round_trips(cipher: FieldCipher) -> None:
    blob = cipher.encrypt("facts", "value", ROW_1, b"")
    assert cipher.decrypt("facts", "value", ROW_1, blob) == b""


def test_byte_format_is_version_nonce_ciphertext_and_tag(cipher: FieldCipher) -> None:
    blob = cipher.encrypt("facts", "value", ROW_1, PLAINTEXT)
    assert blob[0] == 1
    assert len(blob) == 1 + 12 + len(PLAINTEXT) + 16
    assert PLAINTEXT not in blob


def test_each_encryption_uses_a_fresh_nonce(cipher: FieldCipher) -> None:
    first = cipher.encrypt("facts", "value", ROW_1, PLAINTEXT)
    second = cipher.encrypt("facts", "value", ROW_1, PLAINTEXT)
    assert first[1:13] != second[1:13]
    assert first != second


def test_every_tampered_byte_raises(cipher: FieldCipher) -> None:
    blob = cipher.encrypt("facts", "value", ROW_1, PLAINTEXT)
    for index in range(len(blob)):
        with pytest.raises(DecryptionError):
            cipher.decrypt("facts", "value", ROW_1, flip_bit(blob, index))


@pytest.mark.parametrize("length", [0, 1, 13, 28])
def test_truncated_blob_raises(cipher: FieldCipher, length: int) -> None:
    blob = cipher.encrypt("facts", "value", ROW_1, b"")
    assert len(blob) == 29
    with pytest.raises(DecryptionError):
        cipher.decrypt("facts", "value", ROW_1, blob[:length])


def test_another_row_raises(cipher: FieldCipher) -> None:
    blob = cipher.encrypt("facts", "value", ROW_1, PLAINTEXT)
    with pytest.raises(DecryptionError):
        cipher.decrypt("facts", "value", ROW_2, blob)


def test_another_column_raises(cipher: FieldCipher) -> None:
    blob = cipher.encrypt("facts", "value", ROW_1, PLAINTEXT)
    with pytest.raises(DecryptionError):
        cipher.decrypt("facts", "source_text", ROW_1, blob)


def test_another_table_raises(cipher: FieldCipher) -> None:
    blob = cipher.encrypt("facts", "value", ROW_1, PLAINTEXT)
    with pytest.raises(DecryptionError):
        cipher.decrypt("drafts", "value", ROW_1, blob)


def test_another_users_associated_data_raises(dek: DataKey) -> None:
    # Same key, different user id: only the associated data differs.
    blob = FieldCipher(dek, USER_A).encrypt("facts", "value", ROW_1, PLAINTEXT)
    with pytest.raises(DecryptionError):
        FieldCipher(dek, USER_B).decrypt("facts", "value", ROW_1, blob)


def test_wrong_data_key_raises(cipher: FieldCipher) -> None:
    blob = cipher.encrypt("facts", "value", ROW_1, PLAINTEXT)
    with pytest.raises(DecryptionError):
        FieldCipher(generate_data_key(), USER_A).decrypt("facts", "value", ROW_1, blob)


@pytest.mark.parametrize("name", ["", "Facts", "facts/value", "1facts", "facts value", "fäcts"])
def test_table_and_column_must_be_plain_identifiers(cipher: FieldCipher, name: str) -> None:
    # A "/" would let table "a/b" + column "c" collide with table "a" + column "b/c".
    with pytest.raises(ValueError):
        cipher.encrypt(name, "value", ROW_1, PLAINTEXT)
    with pytest.raises(ValueError):
        cipher.encrypt("facts", name, ROW_1, PLAINTEXT)


def test_ids_must_be_uuid_objects(dek: DataKey, cipher: FieldCipher) -> None:
    with pytest.raises(TypeError):
        cipher.encrypt("facts", "value", str(ROW_1), PLAINTEXT)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        FieldCipher(dek, str(USER_A)).encrypt("facts", "value", ROW_1, PLAINTEXT)  # type: ignore[arg-type]


def test_decryption_error_does_not_contain_the_blob(cipher: FieldCipher) -> None:
    blob = cipher.encrypt("facts", "value", ROW_1, PLAINTEXT)
    with pytest.raises(DecryptionError) as error:
        cipher.decrypt("facts", "value", ROW_2, blob)
    assert blob.hex() not in str(error.value)
    assert repr(blob) not in str(error.value)


def test_cipher_repr_and_str_contain_no_key_material(dek: DataKey, cipher: FieldCipher) -> None:
    material = dek.get_secret_value()
    for text in (repr(cipher), str(cipher)):
        for rendering in (material.hex(), base64.b64encode(material).decode(), repr(material)):
            assert rendering not in text


def test_field_key_is_derived_not_the_data_key_itself(dek: DataKey, cipher: FieldCipher) -> None:
    # ADR-0009 amendment: the DEK only feeds HKDF, never AES-GCM directly.
    raw = AESGCM(dek.get_secret_value())
    blob = cipher.encrypt("facts", "value", ROW_1, PLAINTEXT)
    associated_data = f"raindeer/v1/facts/value/{ROW_1}/{USER_A}".encode()
    with pytest.raises(InvalidTag):
        raw.decrypt(blob[1:13], blob[13:], associated_data)

    nonce = b"\x00" * 12
    direct = bytes([1]) + nonce + raw.encrypt(nonce, PLAINTEXT, associated_data)
    with pytest.raises(DecryptionError):
        cipher.decrypt("facts", "value", ROW_1, direct)


def test_payload_hash_is_32_bytes_and_stable(dek: DataKey) -> None:
    first = event_payload_hash(dek, PLAINTEXT)
    assert len(first) == 32
    assert event_payload_hash(dek, PLAINTEXT) == first
    assert event_payload_hash(dek, PLAINTEXT + b" ") != first


def test_payload_hash_differs_between_users_keys() -> None:
    assert event_payload_hash(generate_data_key(), PLAINTEXT) != event_payload_hash(
        generate_data_key(), PLAINTEXT
    )


def test_payload_hash_key_is_derived_not_the_data_key_itself(dek: DataKey) -> None:
    direct = hmac.new(dek.get_secret_value(), PLAINTEXT, hashlib.sha256).digest()
    assert event_payload_hash(dek, PLAINTEXT) != direct
