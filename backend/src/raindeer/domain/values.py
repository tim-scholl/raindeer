"""Value types: Money in integer cents, date periods, and the tagged fact value union."""

from datetime import date
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import Field, StrictBool, StrictInt, StringConstraints, model_validator

from raindeer.domain.base import DomainModel


class Money(DomainModel):
    """An amount in euro cents. Only integers: no floats or decimals anywhere near money."""

    cents: StrictInt
    currency: Literal["EUR"] = "EUR"

    @classmethod
    def zero(cls) -> Self:
        return cls(cents=0)

    def __add__(self, other: object) -> "Money":
        if not isinstance(other, Money):
            return NotImplemented
        return Money(cents=self.cents + other.cents)

    def __sub__(self, other: object) -> "Money":
        if not isinstance(other, Money):
            return NotImplemented
        return Money(cents=self.cents - other.cents)

    def __neg__(self) -> "Money":
        return Money(cents=-self.cents)

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, Money):
            return NotImplemented
        return self.cents < other.cents

    def __le__(self, other: object) -> bool:
        if not isinstance(other, Money):
            return NotImplemented
        return self.cents <= other.cents

    def __gt__(self, other: object) -> bool:
        if not isinstance(other, Money):
            return NotImplemented
        return self.cents > other.cents

    def __ge__(self, other: object) -> bool:
        if not isinstance(other, Money):
            return NotImplemented
        return self.cents >= other.cents


class DatePeriod(DomainModel):
    """Inclusive date range; `end=None` means open-ended."""

    start: date
    end: date | None = None

    @model_validator(mode="after")
    def _end_not_before_start(self) -> Self:
        if self.end is not None and self.end < self.start:
            raise ValueError("end is before start")
        return self

    def contains(self, day: date) -> bool:
        return self.start <= day and (self.end is None or day <= self.end)


class FactValueType(StrEnum):
    MONEY = "money"
    INTEGER = "integer"
    BOOLEAN = "boolean"
    DATE = "date"
    PERIOD = "period"
    CODE = "code"


# Codes are machine tokens (e.g. "rental"); display text comes from the i18n files.
Code = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_]*$", max_length=64)]


class MoneyValue(DomainModel):
    type: Literal[FactValueType.MONEY] = FactValueType.MONEY
    value: Money


class IntegerValue(DomainModel):
    type: Literal[FactValueType.INTEGER] = FactValueType.INTEGER
    value: StrictInt


class BooleanValue(DomainModel):
    type: Literal[FactValueType.BOOLEAN] = FactValueType.BOOLEAN
    value: StrictBool


class DateValue(DomainModel):
    type: Literal[FactValueType.DATE] = FactValueType.DATE
    value: date


class PeriodValue(DomainModel):
    type: Literal[FactValueType.PERIOD] = FactValueType.PERIOD
    value: DatePeriod


class CodeValue(DomainModel):
    type: Literal[FactValueType.CODE] = FactValueType.CODE
    value: Code


FactValue = Annotated[
    MoneyValue | IntegerValue | BooleanValue | DateValue | PeriodValue | CodeValue,
    Field(discriminator="type"),
]
