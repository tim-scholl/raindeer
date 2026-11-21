"""Fact key registry v1 for the unemployed-renter persona."""

import re
from datetime import date

import pytest

from raindeer.domain.fact_keys import (
    FACT_KEYS,
    FactCategory,
    FactValueError,
    ProvenanceKind,
    Unit,
    fact_key,
    fact_month,
    validate_fact_value,
)
from raindeer.domain.values import (
    BooleanValue,
    CodeValue,
    DateValue,
    FactValueType,
    IntegerValue,
    Money,
    MoneyValue,
)

KEY_PATTERN = re.compile(r"^[a-z]+\.[a-z][a-z0-9_]*$")


def test_keys_are_unique_and_well_formed() -> None:
    keys = [spec.key for spec in FACT_KEYS.values()]
    assert len(keys) == len(set(keys))
    for key, spec in FACT_KEYS.items():
        assert key == spec.key
        assert KEY_PATTERN.match(key), key
        assert key.split(".")[0] == spec.category.value


def test_every_persona_category_has_keys() -> None:
    assert {spec.category for spec in FACT_KEYS.values()} == set(FactCategory)
    assert {c.value for c in FactCategory} == {
        "household",
        "housing",
        "income",
        "situation",
        "benefits",
        "expenses",
    }


def test_units_fit_value_types() -> None:
    for spec in FACT_KEYS.values():
        if spec.value_type is FactValueType.MONEY:
            assert spec.unit in {Unit.EUR, Unit.EUR_PER_MONTH}, spec.key
        elif spec.value_type is FactValueType.INTEGER:
            assert spec.unit is Unit.PERSONS, spec.key
        else:
            assert spec.unit is None, spec.key


def test_codes_only_on_code_keys() -> None:
    for spec in FACT_KEYS.values():
        if spec.codes is not None:
            assert spec.value_type is FactValueType.CODE, spec.key
            assert spec.codes, spec.key


def test_rent_key_from_the_plan_exists() -> None:
    spec = fact_key("housing.rent_monthly")
    assert spec.value_type is FactValueType.MONEY
    assert spec.unit is Unit.EUR_PER_MONTH


def test_unknown_key_raises() -> None:
    with pytest.raises(FactValueError, match="unknown fact key"):
        fact_key("housing.castle_count")


def test_validate_accepts_matching_values() -> None:
    validate_fact_value("housing.rent_monthly", MoneyValue(value=Money(cents=78_000)))
    validate_fact_value("household.adults", IntegerValue(value=1))
    validate_fact_value("benefits.receives_yleistuki", BooleanValue(value=True))
    validate_fact_value("housing.type", CodeValue(value="rental"))
    validate_fact_value("situation.since", DateValue(value=date(2026, 4, 30)))


def test_validate_rejects_wrong_type() -> None:
    with pytest.raises(FactValueError, match="expects money"):
        validate_fact_value("housing.rent_monthly", IntegerValue(value=780))


def test_validate_rejects_code_outside_the_list() -> None:
    with pytest.raises(FactValueError, match="not an allowed code"):
        validate_fact_value("housing.type", CodeValue(value="castle"))


def test_validate_rejects_negative_amounts_and_counts() -> None:
    with pytest.raises(FactValueError, match="negative"):
        validate_fact_value("housing.rent_monthly", MoneyValue(value=Money(cents=-1)))
    with pytest.raises(FactValueError, match="negative"):
        validate_fact_value("household.children", IntegerValue(value=-1))


def test_provenance_kinds() -> None:
    assert {k.value for k in ProvenanceKind} == {
        "document",
        "calculated",
        "estimated",
        "user",
        "unknown",
        # A What if answer's AI estimate (ADR-0033, task 11.3).
        "ai_estimate",
        # A statute's amount in a What if answer (phase 11, L6).
        "law",
    }


def test_income_keys_and_the_study_aid_are_periodic_and_only_they() -> None:
    periodic = {spec.key for spec in FACT_KEYS.values() if spec.periodic}
    income = {spec.key for spec in FACT_KEYS.values() if spec.category is FactCategory.INCOME}
    # The study aid of a month (phase 12, D9): EUR a month, one fact per month.
    assert periodic == income | {"benefits.study_aid_monthly"}
    assert income == {"income.earned_monthly_gross", "income.other_monthly"}


def test_the_study_aid_is_money_a_month() -> None:
    spec = fact_key("benefits.study_aid_monthly")
    assert spec.category is FactCategory.BENEFITS
    assert spec.value_type is FactValueType.MONEY
    assert spec.unit is Unit.EUR_PER_MONTH
    assert fact_month("benefits.study_aid_monthly", date(2026, 9, 1)) == date(2026, 9, 1)


def test_fact_month_is_the_first_day_for_periodic_keys() -> None:
    assert fact_month("income.other_monthly", date(2026, 8, 17)) == date(2026, 8, 1)
    assert fact_month("housing.rent_monthly", date(2026, 8, 17)) is None
    assert fact_month("housing.rent_monthly", None) is None
    with pytest.raises(FactValueError, match="needs a month"):
        fact_month("income.other_monthly", None)
