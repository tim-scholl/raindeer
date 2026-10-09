"""Plausibility rule kinds the document specs name, with their bounds (ADR-0016).

The specs pick rules from this closed set; `intake/validation.py` implements one check per kind.
A rule that fails marks the fields it refers to `needs_review`. Each kind lists the fields it
reads and the kind each must have, so a spec can be checked against its model.
"""

from typing import Annotated, Literal, Self

from pydantic import Field, StrictInt, model_validator

from raindeer.domain.base import DomainModel
from raindeer.domain.extraction.common import FieldKind, FieldPath

FieldRef = tuple[FieldPath, FieldKind]


class DateRange(DomainModel):
    """The date lies at most `max_years_back` before and `max_days_ahead` after the day the
    document was received; 0 days ahead means it can't be in the future."""

    rule: Literal["date_range"]
    field: FieldPath
    max_years_back: Annotated[StrictInt, Field(ge=0)]
    max_days_ahead: Annotated[StrictInt, Field(ge=0)]

    def referenced_fields(self) -> tuple[FieldRef, ...]:
        return ((self.field, FieldKind.DATE),)


class DateOrder(DomainModel):
    """`earlier` is on or before `later` when both are present."""

    rule: Literal["date_order"]
    earlier: FieldPath
    later: FieldPath

    def referenced_fields(self) -> tuple[FieldRef, ...]:
        return ((self.earlier, FieldKind.DATE), (self.later, FieldKind.DATE))


class DateWithin(DomainModel):
    """The date lies inside the period (an open end counts as open)."""

    rule: Literal["date_within"]
    field: FieldPath
    period: FieldPath

    def referenced_fields(self) -> tuple[FieldRef, ...]:
        return ((self.field, FieldKind.DATE), (self.period, FieldKind.PERIOD))


class PeriodOrder(DomainModel):
    """The period's end is not before its start."""

    rule: Literal["period_order"]
    field: FieldPath

    def referenced_fields(self) -> tuple[FieldRef, ...]:
        return ((self.field, FieldKind.PERIOD),)


class AmountRange(DomainModel):
    """The amount lies within the bounds, both inclusive, in cents."""

    rule: Literal["amount_range"]
    field: FieldPath
    min_cents: StrictInt
    max_cents: StrictInt

    @model_validator(mode="after")
    def _min_not_above_max(self) -> Self:
        if self.min_cents > self.max_cents:
            raise ValueError("min_cents is above max_cents")
        return self

    def referenced_fields(self) -> tuple[FieldRef, ...]:
        return ((self.field, FieldKind.MONEY),)


class IntegerRange(DomainModel):
    """The integer lies within the bounds, both inclusive."""

    rule: Literal["integer_range"]
    field: FieldPath
    min: StrictInt
    max: StrictInt

    @model_validator(mode="after")
    def _min_not_above_max(self) -> Self:
        if self.min > self.max:
            raise ValueError("min is above max")
        return self

    def referenced_fields(self) -> tuple[FieldRef, ...]:
        return ((self.field, FieldKind.INTEGER),)


class SumEquals(DomainModel):
    """`total` equals the `plus` amounts minus the `minus` amounts, to the cent. A path inside
    a list sums over its items."""

    rule: Literal["sum_equals"]
    total: FieldPath
    plus: Annotated[tuple[FieldPath, ...], Field(min_length=1)]
    minus: tuple[FieldPath, ...]

    def referenced_fields(self) -> tuple[FieldRef, ...]:
        paths = (self.total, *self.plus, *self.minus)
        return tuple((path, FieldKind.MONEY) for path in paths)


ExtractionRule = Annotated[
    DateRange | DateOrder | DateWithin | PeriodOrder | AmountRange | IntegerRange | SumEquals,
    Field(discriminator="rule"),
]
