"""Fact key registry v1 for the MVP persona (unemployed, renting, possibly on toimeentulotuki).

Every fact's `key` must be registered here; the value type and code list are checked when a
Fact is built. The list is a draft for owner review (STATUS.md), not a legal rule set.
"""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from types import MappingProxyType

from raindeer.domain.values import (
    FactValue,
    FactValueType,
    IntegerValue,
    MoneyValue,
)


class FactCategory(StrEnum):
    HOUSEHOLD = "household"
    HOUSING = "housing"
    INCOME = "income"
    SITUATION = "situation"
    BENEFITS = "benefits"
    EXPENSES = "expenses"


class Unit(StrEnum):
    EUR = "eur"
    EUR_PER_MONTH = "eur_per_month"
    PERSONS = "persons"


class ProvenanceKind(StrEnum):
    """Where a value comes from; shown as the provenance badge on every value."""

    DOCUMENT = "document"
    CALCULATED = "calculated"
    ESTIMATED = "estimated"
    USER = "user"  # includes onboarding answers
    UNKNOWN = "unknown"
    # An amount a model computed in a What if answer where no engine covers it (ADR-0033): shown
    # with its working and sources, never a fact's, a benefit's or a deadline's.
    AI_ESTIMATE = "ai_estimate"
    # A reviewed parameter's value said in a What if answer, stated by the law its claim cites
    # (L6); never a fact's.
    LAW = "law"


class FactValueError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class FactKeySpec:
    key: str
    category: FactCategory
    value_type: FactValueType
    unit: Unit | None = None
    # Allowed codes for CODE keys; None means any well-formed code (e.g. a municipality number).
    codes: frozenset[str] | None = None
    # The value belongs to one calendar month: one confirmed fact per key and month (ADR-0016).
    periodic: bool = False


def _spec(
    key: str,
    value_type: FactValueType,
    unit: Unit | None = None,
    codes: set[str] | None = None,
    *,
    periodic: bool = False,
) -> FactKeySpec:
    category = FactCategory(key.split(".", 1)[0])
    frozen_codes = frozenset(codes) if codes else None
    return FactKeySpec(key, category, value_type, unit, frozen_codes, periodic)


_M, _I, _B, _D, _C = (
    FactValueType.MONEY,
    FactValueType.INTEGER,
    FactValueType.BOOLEAN,
    FactValueType.DATE,
    FactValueType.CODE,
)

_SPECS = [
    # Household: people who live and share costs with the user, the user included.
    _spec("household.adults", _I, Unit.PERSONS),
    _spec("household.children", _I, Unit.PERSONS),
    # The other adults' gross income together; set by a household change (ADR-0029), not asked in
    # onboarding yet. Not periodic: it holds from its validity start until changed.
    _spec("household.others_income_monthly_gross", _M, Unit.EUR_PER_MONTH),
    # Housing and rent
    _spec(
        "housing.type",
        _C,
        codes={"rental", "right_of_occupancy", "owner_occupied", "subtenant", "other"},
    ),
    _spec("housing.rent_monthly", _M, Unit.EUR_PER_MONTH),
    # Water, heating and similar charges paid on top of the rent.
    _spec("housing.utilities_monthly", _M, Unit.EUR_PER_MONTH),
    # Statistics Finland municipality number (three digits).
    _spec("housing.municipality", _C),
    # Income
    _spec("income.earned_monthly_gross", _M, Unit.EUR_PER_MONTH, periodic=True),
    _spec("income.other_monthly", _M, Unit.EUR_PER_MONTH, periodic=True),
    # Main situation
    _spec(
        "situation.main",
        _C,
        codes={"unemployed", "part_time_work", "full_time_work", "student", "other"},
    ),
    _spec("situation.since", _D),
    # Current benefits
    _spec("benefits.receives_yleistuki", _B),
    _spec("benefits.receives_housing_allowance", _B),
    _spec("benefits.receives_toimeentulotuki", _B),
    # The study grant and housing supplement of one month together, as the student enters them
    # (ADR-0034, phase 12 D9); a month with an amount above zero is an aid month.
    _spec("benefits.study_aid_monthly", _M, Unit.EUR_PER_MONTH, periodic=True),
    # Recent large expenses (one-off)
    _spec("expenses.large_recent_amount", _M, Unit.EUR),
    _spec("expenses.large_recent_kind", _C, codes={"health_care", "dental", "housing", "other"}),
]

FACT_KEYS: MappingProxyType[str, FactKeySpec] = MappingProxyType({s.key: s for s in _SPECS})


def fact_key(key: str) -> FactKeySpec:
    try:
        return FACT_KEYS[key]
    except KeyError:
        raise FactValueError(f"unknown fact key {key!r}") from None


def fact_month(key: str, valid_from: date | None) -> date | None:
    """The month a periodic key's fact belongs to, as its first day; None for other keys."""
    if not fact_key(key).periodic:
        return None
    if valid_from is None:
        raise FactValueError(f"{key} needs a month")
    return valid_from.replace(day=1)


def validate_fact_value(key: str, value: FactValue) -> None:
    """Raise FactValueError unless `value` fits the registered key."""
    spec = fact_key(key)
    if value.type is not spec.value_type:
        raise FactValueError(f"{key} expects {spec.value_type}, got {value.type}")
    if spec.codes is not None and value.value not in spec.codes:
        raise FactValueError(f"{value.value!r} is not an allowed code for {key}")
    if isinstance(value, MoneyValue) and value.value.cents < 0:
        raise FactValueError(f"{key} can't be negative")
    if isinstance(value, IntegerValue) and value.value < 0:
        raise FactValueError(f"{key} can't be negative")
