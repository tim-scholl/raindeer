"""Checksums for the identifiers placed in synthetic documents.

The sources hold literal values; these checks keep them valid, so the deterministic recognizers
of ADR-0017 (henkilötunnus mod 31, IBAN mod 97) see the same shapes as in real documents. The
IBANs pass mod 97 but not the national check digit of the account number, which should keep
them from being real accounts (owner review, task 3.3).
"""

import re
from datetime import date

_HETU = re.compile(r"^(\d{2})(\d{2})(\d{2})([-+A-FU-Y])(\d{3})([0-9A-Y])$")
_HETU_CHECK = "0123456789ABCDEFHJKLMNPRSTUVWXY"
_CENTURIES = {"+": 1800, **dict.fromkeys("-UVWXY", 1900), **dict.fromkeys("ABCDEF", 2000)}
# Individual numbers 900-999 are reserved for test use.
_TEST_RANGE = range(900, 1000)


def hetu_check_char(birth: str, individual: str) -> str:
    """The check character of a henkilötunnus: DDMMYY and NNN as one number, mod 31."""
    return _HETU_CHECK[int(birth + individual) % 31]


def is_test_hetu(value: str) -> bool:
    """A well-formed henkilötunnus with an individual number in the test range."""
    match = _HETU.match(value)
    if match is None:
        return False
    day, month, year, sign, individual, check = match.groups()
    try:
        date(_CENTURIES[sign] + int(year), int(month), int(day))
    except ValueError:
        return False
    return (
        int(individual) in _TEST_RANGE and hetu_check_char(day + month + year, individual) == check
    )


def is_valid_iban(value: str) -> bool:
    """An IBAN whose check digits pass mod 97; spaces in the printed form are ignored."""
    compact = value.replace(" ", "")
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", compact):
        return False
    rearranged = compact[4:] + compact[:4]
    return int("".join(str(int(char, 36)) for char in rearranged)) % 97 == 1


def passes_finnish_account_check(iban: str) -> bool:
    """Whether a Finnish IBAN's account number passes its national check digit (Luhn)."""
    compact = iban.replace(" ", "")
    if not compact.startswith("FI") or not compact[4:].isdigit():
        return False
    total = 0
    for position, char in enumerate(reversed(compact[4:])):
        digit = int(char) * (2 if position % 2 else 1)
        total += digit - 9 if digit > 9 else digit
    return total % 10 == 0
