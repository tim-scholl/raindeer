"""The rules' parameters for one month (ADR-0028, D15, D19).

Scalar amounts and rates come from the reviewed `parameters` rows, each with its source (a corpus
section version or an external snapshot); the command running the rules reads them and builds a
`RuleParameters` with `for_month`, so the engine never reads the database. Tables (municipality
groups, heating regions, housing norms) are the generated data of `reference/`, bundled as
`RuleTables`.

A month after a parameter's last period (the next index review) uses the last known value,
marked `assumed_unchanged`: its results are estimates (D15).
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Self

from pydantic import model_validator

from raindeer.domain.base import DomainModel
from raindeer.domain.corpus import ParameterName, ParameterSource, ParameterUnit, ServedParameter
from raindeer.domain.values import Money
from raindeer.engines.rules import reference
from raindeer.engines.rules.reference import (
    HeatingRegion,
    HousingAllowanceGroup,
    HousingNorm,
    Municipality,
)
from raindeer.engines.rules.rounding import fraction


class MissingParameterError(LookupError):
    """No reviewed parameter `name` for `month`: the rules can't compute that month."""

    def __init__(self, name: str, month: date) -> None:
        self.name = name
        self.month = month
        super().__init__(f"no parameter {name!r} for {month:%Y-%m}")


class ParameterUnitError(ValueError):
    """A parameter read in another unit than it is stored in."""


class RuleParameter(DomainModel):
    """One parameter value used for a month, with its period and source, as the trace shows it.
    `assumed_unchanged`: the month is after the period, the last known value is used (D15)."""

    name: ParameterName
    value: Decimal
    unit: ParameterUnit
    valid_from: date
    valid_to: date | None
    source: ParameterSource
    assumed_unchanged: bool = False

    @property
    def money(self) -> Money:
        """A euro amount (at most cents) in cents."""
        self.expect_unit(ParameterUnit.EUR)
        cents = self.value * 100
        if cents != cents.to_integral_value():
            raise ParameterUnitError(f"{self.name} has more than cents: {self.value}")
        return Money(cents=int(cents))

    @property
    def fraction(self) -> Decimal:
        """A per cent figure as a ratio: 70 → 0.7."""
        self.expect_unit(ParameterUnit.PERCENT)
        return fraction(self.value)

    def expect_unit(self, unit: ParameterUnit) -> None:
        if self.unit is not unit:
            raise ParameterUnitError(f"{self.name} is in {self.unit}, not {unit}")


def _chosen(name: str, periods: list[ServedParameter], month: date) -> RuleParameter | None:
    in_force = [
        p for p in periods if p.valid_from <= month and (p.valid_to is None or month < p.valid_to)
    ]
    if len(in_force) > 1:
        raise ValueError(f"{name}: {len(in_force)} periods in force on {month}")
    if in_force:
        return _rule_parameter(in_force[0], assumed_unchanged=False)
    ended = [p for p in periods if p.valid_to is not None and p.valid_to <= month]
    if not ended:
        return None
    latest = max(ended, key=lambda p: p.valid_from)
    return _rule_parameter(latest, assumed_unchanged=True)


def _rule_parameter(served: ServedParameter, *, assumed_unchanged: bool) -> RuleParameter:
    return RuleParameter(
        name=served.name,
        value=served.value,
        unit=served.unit,
        valid_from=served.valid_from,
        valid_to=served.valid_to,
        source=served.source,
        assumed_unchanged=assumed_unchanged,
    )


class RuleParameters(DomainModel):
    """The parameters for one month, by name. Read them typed by unit (`eur`, `percent`,
    `days`); a name without a value raises `MissingParameterError` naming it."""

    month: date
    parameters: Mapping[ParameterName, RuleParameter]

    @model_validator(mode="after")
    def _first_day(self) -> Self:
        if self.month.day != 1:
            raise ValueError("month is the first day of a month")
        return self

    @classmethod
    def for_month(cls, month: date, served: Iterable[ServedParameter]) -> Self:
        """From served parameters, any number of periods per name: the period in force on the
        month's first day, else the latest one that ended before it (assumed unchanged, D15). A
        name with only later periods is left out. Two periods in force at once are refused."""
        if month.day != 1:
            raise ValueError("month is the first day of a month")
        by_name: dict[str, list[ServedParameter]] = defaultdict(list)
        for parameter in served:
            by_name[parameter.name].append(parameter)
        chosen = {name: _chosen(name, periods, month) for name, periods in by_name.items()}
        return cls(
            month=month,
            parameters={name: p for name, p in sorted(chosen.items()) if p is not None},
        )

    @property
    def assumed_unchanged(self) -> frozenset[str]:
        """The names whose last known value is carried forward into this month."""
        return frozenset(n for n, p in self.parameters.items() if p.assumed_unchanged)

    def eur(self, name: str) -> RuleParameter:
        return self._get(name, ParameterUnit.EUR)

    def percent(self, name: str) -> RuleParameter:
        return self._get(name, ParameterUnit.PERCENT)

    def days(self, name: str) -> RuleParameter:
        return self._get(name, ParameterUnit.DAYS)

    def _get(self, name: str, unit: ParameterUnit) -> RuleParameter:
        found = self.parameters.get(name)
        if found is None:
            raise MissingParameterError(name, self.month)
        found.expect_unit(unit)
        return found


@dataclass(frozen=True, slots=True)
class RuleTables:
    """The reference tables the rules read, keyed by municipality code (D19)."""

    municipalities: Mapping[str, Municipality]
    housing_allowance_groups: Mapping[str, HousingAllowanceGroup]
    heating_regions: Mapping[str, HeatingRegion]
    # By year (2026, 2027), then municipality.
    housing_norms: Mapping[int, Mapping[str, HousingNorm]]
    version: str


REFERENCE_TABLES = RuleTables(
    municipalities=reference.MUNICIPALITIES,
    housing_allowance_groups=reference.HOUSING_ALLOWANCE_GROUPS,
    heating_regions=reference.HEATING_REGIONS,
    housing_norms=reference.HOUSING_NORMS,
    version=reference.TABLE_VERSION,
)
