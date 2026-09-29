"""Money, DatePeriod and the tagged FactValue union."""

from datetime import date
from decimal import Decimal

import pytest
from pydantic import TypeAdapter, ValidationError

from raindeer.domain.values import (
    BooleanValue,
    CodeValue,
    DatePeriod,
    FactValue,
    FactValueType,
    IntegerValue,
    Money,
    MoneyValue,
)


def test_money_holds_integer_cents_in_eur() -> None:
    rent = Money(cents=78_000)
    assert rent.cents == 78_000
    assert rent.currency == "EUR"


@pytest.mark.parametrize("bad", [780.0, Decimal("780.00"), "78000", True, None])
def test_money_rejects_non_integer_cents(bad: object) -> None:
    with pytest.raises(ValidationError):
        Money(cents=bad)


def test_money_rejects_other_currencies() -> None:
    with pytest.raises(ValidationError):
        Money(cents=100, currency="USD")


def test_money_arithmetic_and_ordering() -> None:
    a = Money(cents=41_200)
    b = Money(cents=83_300)
    assert a + b == Money(cents=124_500)
    assert b - a == Money(cents=42_100)
    assert a - b == Money(cents=-42_100)
    assert -a == Money(cents=-41_200)
    assert a < b
    assert Money.zero() == Money(cents=0)


def test_money_does_not_mix_with_numbers() -> None:
    with pytest.raises(TypeError):
        _ = Money(cents=100) + 1
    with pytest.raises(TypeError):
        _ = Money(cents=100) < 1


def test_money_is_frozen() -> None:
    with pytest.raises(ValidationError):
        Money(cents=1).cents = 2


def test_money_round_trips_through_json() -> None:
    money = Money(cents=-12_345)
    assert Money.model_validate_json(money.model_dump_json()) == money


def test_date_period_bounds() -> None:
    period = DatePeriod(start=date(2026, 5, 1), end=date(2026, 10, 31))
    assert period.contains(date(2026, 5, 1))
    assert period.contains(date(2026, 10, 31))
    assert not period.contains(date(2026, 11, 1))
    assert not period.contains(date(2026, 4, 30))


def test_date_period_open_end() -> None:
    period = DatePeriod(start=date(2026, 5, 1))
    assert period.end is None
    assert period.contains(date(2040, 1, 1))


def test_date_period_rejects_end_before_start() -> None:
    with pytest.raises(ValidationError, match="end"):
        DatePeriod(start=date(2026, 5, 2), end=date(2026, 5, 1))


def test_date_period_single_day() -> None:
    assert DatePeriod(start=date(2026, 5, 1), end=date(2026, 5, 1)).contains(date(2026, 5, 1))


FACT_VALUE = TypeAdapter[FactValue](FactValue)


@pytest.mark.parametrize(
    ("raw", "expected_type"),
    [
        ({"type": "money", "value": {"cents": 78_000}}, MoneyValue),
        ({"type": "integer", "value": 2}, IntegerValue),
        ({"type": "boolean", "value": True}, BooleanValue),
        ({"type": "code", "value": "rental"}, CodeValue),
    ],
)
def test_fact_value_is_tagged(raw: dict[str, object], expected_type: type) -> None:
    parsed = FACT_VALUE.validate_python(raw)
    assert isinstance(parsed, expected_type)
    assert FACT_VALUE.validate_json(FACT_VALUE.dump_json(parsed)) == parsed


def test_fact_value_types_cover_every_member() -> None:
    parsed = [
        FACT_VALUE.validate_python(raw)
        for raw in [
            {"type": "money", "value": {"cents": 1}},
            {"type": "integer", "value": 1},
            {"type": "boolean", "value": False},
            {"type": "date", "value": "2026-05-01"},
            {"type": "period", "value": {"start": "2026-05-01", "end": None}},
            {"type": "code", "value": "x"},
        ]
    ]
    assert {value.type for value in parsed} == set(FactValueType)


@pytest.mark.parametrize(
    "raw",
    [
        {"type": "integer", "value": True},
        {"type": "integer", "value": 1.5},
        {"type": "boolean", "value": 1},
        {"type": "code", "value": "Not A Code"},
        {"type": "money", "value": 780},
        {"type": "unknown", "value": 1},
    ],
)
def test_fact_value_rejects_mismatched_values(raw: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        FACT_VALUE.validate_python(raw)
