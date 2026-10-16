"""intake/facts: which facts an extraction proposes and which the review must ask for (ADR-0016).

Payloads are the TEST samples in `samples/`, changed per case. A field that failed validation is
null in the stored payload, so each case nulls the fields it lists as issues.
"""

import copy
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from raindeer.domain.extraction import EXTRACTION_MODELS
from raindeer.domain.extraction.common import ExtractedPeriod
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import DocumentType, ParsePath
from raindeer.domain.models import Extraction, FieldIssue
from raindeer.domain.statuses import ExtractionStatus
from raindeer.domain.values import CodeValue, DatePeriod, Money, MoneyValue, PeriodValue
from raindeer.intake.catalog import load_document_specs
from raindeer.intake.facts import (
    FactPlan,
    MissingFact,
    ProposedFact,
    fact_value,
    plan_facts,
    plan_stored,
)

SAMPLES = Path(__file__).parent / "samples"
NOW = datetime(2026, 10, 13, 9, 0, tzinfo=UTC)
SPECS = load_document_specs()

REGISTER = DocumentType.INCOMES_REGISTER_EXTRACT
PAYSLIP = DocumentType.PAYSLIP
RENTAL = DocumentType.RENTAL_AGREEMENT
INVOICE = DocumentType.INVOICE
KELA = DocumentType.KELA_DECISION

EARNED = "income.earned_monthly_gross"
OTHER = "income.other_monthly"
RENT = "housing.rent_monthly"
UTILITIES = "housing.utilities_monthly"

JUL = (date(2026, 7, 1), date(2026, 7, 31))
AUG = (date(2026, 8, 1), date(2026, 8, 31))
SEP = (date(2026, 9, 1), date(2026, 9, 30))


def _sample(type: DocumentType) -> dict[str, Any]:
    raw: dict[str, Any] = json.loads((SAMPLES / f"{type}.json").read_text(encoding="utf-8"))
    return raw


def _set(payload: dict[str, Any], path: str, value: Any) -> None:
    """Set `entries[1].gross`-style paths in a JSON payload."""
    target: Any = payload
    steps = path.replace("[", ".").replace("]", "").split(".")
    for step in steps[:-1]:
        target = target[int(step)] if step.isdigit() else target[step]
    last = steps[-1]
    if last.isdigit():
        target[int(last)] = value
    else:
        target[last] = value


def _plan(
    type: DocumentType,
    changes: dict[str, Any] | None = None,
    issues: dict[str, set[str]] | None = None,
    payload: dict[str, Any] | None = None,
) -> FactPlan:
    raw = copy.deepcopy(payload if payload is not None else _sample(type))
    for path, value in (changes or {}).items():
        _set(raw, path, value)
    issues = issues or {}
    for path in issues:
        # Validation nulls every field it marks needs_review.
        _set(raw, path, None)
    extraction = EXTRACTION_MODELS[type].model_validate(raw)
    return plan_facts(SPECS[type], extraction, issues)


def _money(cents: int) -> MoneyValue:
    return MoneyValue(value=Money(cents=cents))


def _proposed(key: str, cents: int, month: tuple[date, date]) -> ProposedFact:
    return ProposedFact(key=key, value=_money(cents), valid_from=month[0], valid_to=month[1])


def _entry(type: str, paid: str, cents: int) -> dict[str, Any]:
    return {
        "payer": "TEST Oy",
        "income_type": type,
        "payment_date": paid,
        "earning_period": None,
        "gross": {"cents": cents},
    }


def _register(*entries: dict[str, Any]) -> dict[str, Any]:
    payload = _sample(REGISTER)
    payload["entries"] = list(entries)
    return payload


# --- Single fields -------------------------------------------------------------------------


def test_a_payslip_proposes_its_gross_for_the_payment_month() -> None:
    assert _plan(PAYSLIP) == FactPlan(proposed=(_proposed(EARNED, 120_000, SEP),), missing=())


def test_a_payslip_gross_to_review_is_asked_for_its_known_month() -> None:
    plan = _plan(PAYSLIP, issues={"gross": {"not_in_text"}})

    assert plan.proposed == ()
    assert plan.missing == (
        MissingFact(
            key=EARNED, field="gross", valid_from=SEP[0], valid_to=SEP[1], validity_known=True
        ),
    )


def test_a_payslip_without_a_payment_date_asks_for_the_month_too() -> None:
    plan = _plan(PAYSLIP, issues={"payment_date": {"not_in_text"}})

    assert plan.proposed == ()
    assert plan.missing == (
        MissingFact(
            key=EARNED, field="gross", valid_from=None, valid_to=None, validity_known=False
        ),
    )


def test_a_payslip_issue_elsewhere_changes_nothing() -> None:
    plan = _plan(PAYSLIP, issues={"net": {"sum_mismatch"}, "deductions[1].amount": {"missing"}})

    assert plan == FactPlan(proposed=(_proposed(EARNED, 120_000, SEP),), missing=())


def test_a_fixed_term_rental_proposes_rent_and_utilities_for_its_term() -> None:
    plan = _plan(RENTAL, {"end_date": "2026-12-31"})

    term = {"valid_from": date(2026, 1, 1), "valid_to": date(2026, 12, 31)}
    assert plan == FactPlan(
        proposed=(
            ProposedFact(key=RENT, value=_money(65_000), **term),
            ProposedFact(key=UTILITIES, value=_money(2_500), **term),
        ),
        missing=(),
    )


def test_a_rental_until_further_notice_is_open_ended() -> None:
    # Validation marks the empty end date `missing`: the spec reads null as "until further
    # notice", so the facts are proposed open-ended (for owner review, task 3.12).
    plan = _plan(RENTAL, issues={"end_date": {"missing"}})

    start = {"valid_from": date(2026, 1, 1), "valid_to": None}
    assert plan == FactPlan(
        proposed=(
            ProposedFact(key=RENT, value=_money(65_000), **start),
            ProposedFact(key=UTILITIES, value=_money(2_500), **start),
        ),
        missing=(),
    )


def test_a_rental_end_date_that_failed_a_check_asks_for_the_validity() -> None:
    plan = _plan(RENTAL, issues={"end_date": {"not_in_text"}})

    assert plan.proposed == ()
    assert plan.missing == (
        MissingFact(
            key=RENT,
            field="rent_monthly",
            valid_from=date(2026, 1, 1),
            valid_to=None,
            validity_known=False,
        ),
        MissingFact(
            key=UTILITIES,
            field="utilities_monthly",
            valid_from=date(2026, 1, 1),
            valid_to=None,
            validity_known=False,
        ),
    )


def test_a_rental_start_date_missing_asks_for_the_validity() -> None:
    plan = _plan(RENTAL, {"end_date": "2026-12-31"}, {"start_date": {"missing"}})

    assert [(m.key, m.valid_from, m.valid_to, m.validity_known) for m in plan.missing] == [
        (RENT, None, date(2026, 12, 31), False),
        (UTILITIES, None, date(2026, 12, 31), False),
    ]


def test_a_rent_to_review_leaves_the_utilities_proposed() -> None:
    plan = _plan(RENTAL, issues={"rent_monthly": {"out_of_range"}, "end_date": {"missing"}})

    assert [p.key for p in plan.proposed] == [UTILITIES]
    assert plan.missing == (
        MissingFact(
            key=RENT,
            field="rent_monthly",
            valid_from=date(2026, 1, 1),
            valid_to=None,
            validity_known=True,
        ),
    )


def test_an_invoice_proposes_its_amount_and_kind_from_the_invoice_date() -> None:
    plan = _plan(INVOICE)

    day = date(2026, 9, 2)
    assert plan == FactPlan(
        proposed=(
            ProposedFact(
                key="expenses.large_recent_amount",
                value=_money(34_500),
                valid_from=day,
                valid_to=None,
            ),
            ProposedFact(
                key="expenses.large_recent_kind",
                value=CodeValue(value="dental"),
                valid_from=day,
                valid_to=None,
            ),
        ),
        missing=(),
    )


def test_a_kela_decision_feeds_no_facts() -> None:
    assert _plan(KELA) == FactPlan(proposed=(), missing=())
    assert _plan(KELA, issues={"periods[0].amount": {"not_in_text"}}) == FactPlan(
        proposed=(), missing=()
    )


# --- Lists summed per month ----------------------------------------------------------------


def test_the_register_sample_proposes_one_fact_per_key_and_month() -> None:
    assert _plan(REGISTER) == FactPlan(
        proposed=(_proposed(EARNED, 120_000, JUL), _proposed(OTHER, 35_000, AUG)),
        missing=(),
    )


def test_register_entries_are_summed_per_key_and_payment_month() -> None:
    payload = _register(
        _entry("wages", "2026-08-05", 60_000),
        _entry("benefit", "2026-08-04", 35_000),
        _entry("wages", "2026-08-20", 61_000),
        _entry("other", "2026-08-30", 1_000),
        _entry("wages", "2026-09-05", 59_000),
    )

    assert _plan(REGISTER, payload=payload) == FactPlan(
        proposed=(
            _proposed(EARNED, 121_000, AUG),
            _proposed(EARNED, 59_000, SEP),
            _proposed(OTHER, 36_000, AUG),
        ),
        missing=(),
    )


def test_an_entry_amount_to_review_asks_for_its_months_total() -> None:
    payload = _register(
        _entry("wages", "2026-08-05", 60_000),
        _entry("wages", "2026-08-20", 61_000),
        _entry("benefit", "2026-08-04", 35_000),
        _entry("wages", "2026-09-05", 59_000),
    )

    plan = _plan(REGISTER, payload=payload, issues={"entries[1].gross": {"not_in_text"}})

    assert plan.proposed == (_proposed(EARNED, 59_000, SEP), _proposed(OTHER, 35_000, AUG))
    assert plan.missing == (
        MissingFact(
            key=EARNED,
            field="entries[1].gross",
            valid_from=AUG[0],
            valid_to=AUG[1],
            validity_known=True,
        ),
    )


def test_two_entries_to_review_in_one_month_give_one_slot() -> None:
    payload = _register(
        _entry("wages", "2026-08-05", 60_000),
        _entry("wages", "2026-08-20", 61_000),
    )

    plan = _plan(
        REGISTER,
        payload=payload,
        issues={"entries[1].gross": {"not_in_text"}, "entries[0].gross": {"out_of_range"}},
    )

    assert plan.proposed == ()
    assert [(m.key, m.field, m.valid_from) for m in plan.missing] == [
        (EARNED, "entries[0].gross", AUG[0])
    ]


def test_an_entry_type_to_review_asks_for_every_key_it_could_feed() -> None:
    payload = _register(
        _entry("wages", "2026-08-05", 60_000),
        _entry("benefit", "2026-08-04", 35_000),
        _entry("wages", "2026-09-05", 59_000),
    )

    plan = _plan(REGISTER, payload=payload, issues={"entries[1].income_type": {"not_in_text"}})

    assert plan.proposed == (_proposed(EARNED, 59_000, SEP),)
    assert [(m.key, m.field, m.valid_from, m.validity_known) for m in plan.missing] == [
        (EARNED, "entries[1].gross", AUG[0], True),
        (OTHER, "entries[1].gross", AUG[0], True),
    ]


def test_an_undated_entry_asks_for_month_and_value() -> None:
    payload = _register(
        _entry("wages", "2026-08-05", 60_000),
        _entry("wages", "2026-08-20", 61_000),
    )

    plan = _plan(REGISTER, payload=payload, issues={"entries[1].payment_date": {"missing"}})

    # The other months stay proposed; the user dates the entry and gives that month's total,
    # which replaces the month's proposed fact (for owner review, task 3.12).
    assert plan.proposed == (_proposed(EARNED, 60_000, AUG),)
    assert plan.missing == (
        MissingFact(
            key=EARNED,
            field="entries[1].gross",
            valid_from=None,
            valid_to=None,
            validity_known=False,
        ),
    )


def test_an_entry_without_date_or_type_asks_for_every_key_it_could_feed() -> None:
    payload = _register(_entry("wages", "2026-08-05", 60_000))

    plan = _plan(
        REGISTER,
        payload=payload,
        issues={"entries[0].payment_date": {"missing"}, "entries[0].income_type": {"missing"}},
    )

    assert plan.proposed == ()
    assert [(m.key, m.field, m.validity_known) for m in plan.missing] == [
        (EARNED, "entries[0].gross", False),
        (OTHER, "entries[0].gross", False),
    ]


def test_a_register_without_entries_feeds_no_facts() -> None:
    assert _plan(REGISTER, payload=_register()) == FactPlan(proposed=(), missing=())


def test_a_reporting_period_to_review_changes_nothing() -> None:
    plan = _plan(REGISTER, issues={"reporting_period": {"period_order"}})

    assert [p.key for p in plan.proposed] == [EARNED, OTHER]
    assert plan.missing == ()


@pytest.mark.parametrize("type", list(SPECS))
def test_every_sample_plans_without_missing_values(type: DocumentType) -> None:
    plan = _plan(type, issues={"end_date": {"missing"}} if type is RENTAL else None)

    assert plan.missing == ()
    # Kela decisions feed decisions, not facts.
    assert bool(plan.proposed) is (type is not KELA)


def test_a_period_value_converts_to_a_date_period() -> None:
    # No spec maps a period field to a fact yet; the conversion is still covered.
    period = ExtractedPeriod(start=date(2026, 8, 1), end=None)
    assert fact_value(period) == PeriodValue(value=DatePeriod(start=date(2026, 8, 1)))
    assert fact_value(ExtractedPeriod(start=None, end=date(2026, 8, 1))) is None
    assert fact_value(ExtractedPeriod(start=date(2026, 8, 2), end=date(2026, 8, 1))) is None


def test_a_stored_payload_that_doesnt_fit_names_no_value() -> None:
    extraction = Extraction(
        id=new_id(),
        user_id=new_id(),
        origin_event_id=new_id(),
        created_at=NOW,
        updated_at=NOW,
        document_id=new_id(),
        schema_type=PAYSLIP.value,
        schema_version="1",
        payload={**_sample(PAYSLIP), "gross": "TEST-sentinel-not-money"},
        model_alias="raindeer-extract",
        prompt_version="extract_payslip@1",
        parse_path=ParsePath.TEXT_LAYER,
        status=ExtractionStatus.RECORDED,
    )

    with pytest.raises(ValueError, match="doesn't fit its model") as refused:
        plan_stored(extraction, SPECS)
    assert "TEST-sentinel" not in str(refused.value)
    assert refused.value.__cause__ is None and refused.value.__suppress_context__


def test_a_stored_extraction_is_planned_from_its_issues() -> None:
    payload = _sample(PAYSLIP) | {"gross": None}
    extraction = Extraction(
        id=new_id(),
        user_id=new_id(),
        origin_event_id=new_id(),
        created_at=NOW,
        updated_at=NOW,
        document_id=new_id(),
        schema_type=PAYSLIP.value,
        schema_version="1",
        payload=payload,
        model_alias="raindeer-extract",
        prompt_version="extract_payslip@1",
        parse_path=ParsePath.TEXT_LAYER,
        validation_errors=(
            FieldIssue(field="gross", reason="not_in_text"),
            FieldIssue(field="gross", reason="out_of_range"),
        ),
        status=ExtractionStatus.RECORDED,
    )

    assert plan_stored(extraction, SPECS) == _plan(PAYSLIP, issues={"gross": {"not_in_text"}})
