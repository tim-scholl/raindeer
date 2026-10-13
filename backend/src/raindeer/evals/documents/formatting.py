"""How values are printed on the synthetic documents: Finnish and Swedish conventions."""

from datetime import date
from typing import Literal

from raindeer.domain.extraction.common import ExtractedPeriod
from raindeer.domain.values import Money

Language = Literal["fi", "sv"]

# Periods, headings and empty cells use an en dash, as Finnish typography does.
EN_DASH = "\u2013"
MISSING = EN_DASH
# The other period separator in use: `1.9.2026 - 30.4.2027` (payslips, some Kela letters).
SPACED_HYPHEN = " - "

_FROM = {"fi": "{date} alkaen", "sv": "fr.o.m. {date}"}
_UNTIL = {"fi": "{date} asti", "sv": "t.o.m. {date}"}


def format_date(value: date, language: Language) -> str:
    """1.9.2026: day and month without leading zeros, as Kela and employers print them."""
    return f"{value.day}.{value.month}.{value.year}"


def format_amount(value: Money) -> str:
    """1 234,56: a space between thousands and a decimal comma, no currency sign."""
    euros, cents = divmod(value.cents, 100)
    return f"{euros:,}".replace(",", " ") + f",{cents:02d}"


def format_money(value: Money, language: Language) -> str:
    return f"{format_amount(value)} €"


def format_period(value: ExtractedPeriod, language: Language, separator: str = EN_DASH) -> str:
    start, end = value.start, value.end
    if start is not None and end is not None:
        return f"{format_date(start, language)}{separator}{format_date(end, language)}"
    if start is not None:
        return _FROM[language].format(date=format_date(start, language))
    if end is not None:
        return _UNTIL[language].format(date=format_date(end, language))
    raise ValueError("a printed period needs at least one date")
