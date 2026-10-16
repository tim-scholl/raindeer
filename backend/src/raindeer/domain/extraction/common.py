"""Shared pieces of the extraction output models and their specs (ADR-0016)."""

from datetime import date
from enum import StrEnum
from typing import Annotated

from pydantic import StringConstraints

from raindeer.domain.base import DomainModel


class FieldKind(StrEnum):
    """What a field of an extraction model holds; the specs' `type` uses the same names."""

    TEXT = "text"
    TEXT_LIST = "text_list"
    CODE = "code"
    INTEGER = "integer"
    MONEY = "money"
    DATE = "date"
    PERIOD = "period"
    OBJECT = "object"
    LIST = "list"


# A field of an extraction: dotted names, `[]` after a list (`entries[].gross`).
FieldPath = Annotated[
    str,
    StringConstraints(pattern=r"^[a-z][a-z0-9_]*(\[\])?(\.[a-z][a-z0-9_]*(\[\])?)*$"),
]
# One value of an extraction: list items by index (`entries[2].gross`), as validation reports it.
IndexedFieldPath = Annotated[
    str,
    StringConstraints(
        pattern=r"^[a-z][a-z0-9_]*(\[[0-9]+\])?(\.[a-z][a-z0-9_]*(\[[0-9]+\])?)*$",
        max_length=200,
    ),
]


class ExtractedPeriod(DomainModel):
    """A period as printed; `end` is None when it is open-ended or not stated.

    Unlike DatePeriod, an end before the start parses: the `period_order` rule then marks this
    one field for review instead of the whole answer failing validation.
    """

    start: date | None
    end: date | None
