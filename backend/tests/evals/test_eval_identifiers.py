"""Checksums of the identifiers the synthetic documents place (ADR-0017 recognizes the same)."""

import pytest

from raindeer.evals.documents.identifiers import (
    hetu_check_char,
    is_test_hetu,
    is_valid_iban,
    passes_finnish_account_check,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        # Individual number 900-999 with the right check character, every century sign.
        ("140392-937D", True),
        ("010203A957W", True),
        ("311299+999E", True),
        ("010150Y912S", True),
        ("010205B901L", True),
        # Outside the test range.
        ("140392-1234", False),
        ("140392-899C", False),
        # Wrong check character.
        ("140392-937E", False),
        # Malformed: no such date, unknown century sign, wrong length.
        ("310292-937D", False),
        ("140392Q937D", False),
        ("140392-937", False),
        ("", False),
    ],
)
def test_is_test_hetu(value: str, expected: bool) -> None:
    assert is_test_hetu(value) is expected


def test_hetu_check_char_follows_mod_31() -> None:
    # 140392937 mod 31 = 13 -> "D" (the alphabet skips G, I, O and Q).
    assert hetu_check_char("140392", "937") == "D"
    assert hetu_check_char("010203", "957") == "W"
    # DVV's published example 131052-308T.
    assert hetu_check_char("131052", "308") == "T"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("FI21 1234 5600 0007 85", True),
        ("FI2112345600000785", True),
        ("DE89 3704 0044 0532 0130 00", True),
        ("FI21 1234 5600 0007 86", False),
        ("FI22 1234 5600 0007 85", False),
        ("FI21 1234", False),
        ("21 1234 5600 0007 85", False),
        ("", False),
    ],
)
def test_is_valid_iban(value: str, expected: bool) -> None:
    assert is_valid_iban(value) is expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        # Account 12345600000785: Luhn sum 40.
        ("FI21 1234 5600 0007 85", True),
        ("FI76 9710 0012 3456 71", False),
        ("DE89 3704 0044 0532 0130 00", False),
    ],
)
def test_passes_finnish_account_check(value: str, expected: bool) -> None:
    assert passes_finnish_account_check(value) is expected
