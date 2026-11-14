"""Test support for `engines.rules.case_inputs` and `engines.rules.assess` (task 6.6): case-file
objects (facts, decisions, a payslip extraction) built in memory, without a database. Values are
TEST values; a Tampere household of one adult unless a test says otherwise.
"""

from collections.abc import Iterable
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from raindeer.domain.extraction import EXTRACTION_SCHEMA_VERSION
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import Authority, BenefitCode, DecisionField, DocumentType, ParsePath
from raindeer.domain.models import Decision, Extraction, Fact
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import DecisionStatus, ExtractionStatus, FactStatus
from raindeer.domain.values import (
    BooleanValue,
    CodeValue,
    DatePeriod,
    FactValue,
    IntegerValue,
    Money,
    MoneyValue,
)
from raindeer.engines.rules.case_inputs import CaseFile
from raindeer.engines.rules.inputs import InputValue

USER = new_id()
EVENT = new_id()
AT = datetime(2026, 11, 10, 9, 0, tzinfo=UTC)
TAMPERE = "837"


def cents(amount: str) -> Money:
    """'812.50' → Money."""
    value = Decimal(amount) * 100
    assert value == value.to_integral_value(), amount
    return Money(cents=int(value))


def _value(value: FactValue | Money | bool | int | str) -> FactValue:
    if isinstance(value, Money):
        return MoneyValue(value=value)
    if isinstance(value, bool):
        return BooleanValue(value=value)
    if isinstance(value, int):
        return IntegerValue(value=value)
    if isinstance(value, str):
        return CodeValue(value=value)
    return value


def _month_bounds(text: str) -> tuple[date, date]:
    year, month = (int(part) for part in text.split("-"))
    first = date(year, month, 1)
    following = date(year + month // 12, month % 12 + 1, 1)
    return first, date.fromordinal(following.toordinal() - 1)


def fact(
    key: str,
    value: FactValue | Money | bool | int | str,
    *,
    month: str | None = None,
    valid_from: date | None = None,
    valid_to: date | None = None,
    status: FactStatus = FactStatus.CONFIRMED,
    source_type: ProvenanceKind = ProvenanceKind.USER,
) -> Fact:
    """A fact; `month` ('2026-09') gives a periodic key's validity."""
    if month is not None:
        valid_from, valid_to = _month_bounds(month)
    return Fact(
        id=new_id(),
        user_id=USER,
        origin_event_id=EVENT,
        created_at=AT,
        updated_at=AT,
        key=key,
        value=_value(value),
        valid_from=valid_from,
        valid_to=valid_to,
        status=status,
        source_type=source_type,
        source_id=new_id() if source_type is ProvenanceKind.DOCUMENT else None,
    )


def household(
    *,
    rent: str | None = "600.00",
    utilities: str | None = None,
    municipality: str | None = TAMPERE,
    adults: int = 1,
    children: int = 0,
) -> list[Fact]:
    """The facts every month needs: household, rent, utilities (when given), municipality."""
    facts = [fact("household.adults", adults), fact("household.children", children)]
    if rent is not None:
        facts.append(fact("housing.rent_monthly", cents(rent)))
    if utilities is not None:
        facts.append(fact("housing.utilities_monthly", cents(utilities)))
    if municipality is not None:
        facts.append(fact("housing.municipality", municipality))
    return facts


def wages(month: str, amount: str) -> Fact:
    return fact("income.earned_monthly_gross", cents(amount), month=month)


def other_income(month: str, amount: str) -> Fact:
    return fact("income.other_monthly", cents(amount), month=month)


def decision(
    benefit: BenefitCode,
    start: str,
    end: str | None,
    amount: str | None,
    *,
    basis: str | None = None,
    status: DecisionStatus = DecisionStatus.ACTIVE,
    decided: date = date(2026, 4, 20),
    document_id: Any = None,
    corrected: Iterable[DecisionField] = (),
) -> Decision:
    """A Kela decision row: period from `start` to `end` (ISO dates, None open-ended), its
    amount (yleistuki: a daily amount) and income basis in euros."""
    return Decision(
        id=new_id(),
        user_id=USER,
        origin_event_id=EVENT,
        created_at=AT,
        updated_at=AT,
        document_id=document_id or new_id(),
        authority=Authority.KELA,
        benefit=benefit,
        decision_date=decided,
        period=DatePeriod(
            start=date.fromisoformat(start), end=None if end is None else date.fromisoformat(end)
        ),
        amount=None if amount is None else cents(amount),
        income_basis_monthly=None if basis is None else cents(basis),
        corrected_fields=tuple(corrected),
        status=status,
    )


def payslip(gross: str | None, withheld: Iterable[str | None]) -> Extraction:
    """A recorded payslip extraction with `withheld` as its withholding tax deductions."""
    deductions = [
        {"kind": "withholding_tax", "amount": None if a is None else cents(a).model_dump()}
        for a in withheld
    ]
    deductions.append({"kind": "pension", "amount": cents("50.00").model_dump()})
    payload = {
        "employer": "TEST Oy",
        "pay_period": {"start": "2026-09-01", "end": "2026-09-30"},
        "payment_date": "2026-09-15",
        "gross": None if gross is None else cents(gross).model_dump(),
        "deductions": deductions,
        "net": None,
    }
    return Extraction(
        id=new_id(),
        user_id=USER,
        origin_event_id=EVENT,
        created_at=AT,
        updated_at=AT,
        document_id=new_id(),
        schema_type=DocumentType.PAYSLIP.value,
        schema_version=EXTRACTION_SCHEMA_VERSION,
        payload=payload,
        model_alias="raindeer-extract",
        prompt_version="extract_payslip/v1",
        parse_path=ParsePath.TEXT_LAYER,
        status=ExtractionStatus.RECORDED,
    )


def rate(value: str) -> InputValue[Decimal]:
    return InputValue[Decimal](
        value=Decimal(value),
        provenance=ProvenanceKind.DOCUMENT,
        sources=(ObjectRef(type=ObjectType.EXTRACTION, id=new_id()),),
    )


def case(
    *facts: Fact | Iterable[Fact],
    decisions: Iterable[Decision] = (),
    withholding: InputValue[Decimal] | None = None,
) -> CaseFile:
    flat: list[Fact] = []
    for item in facts:
        if isinstance(item, Fact):
            flat.append(item)
        else:
            flat.extend(item)
    return CaseFile(facts=tuple(flat), decisions=tuple(decisions), withholding_rate=withholding)


def ref(obj: Fact | Decision | Extraction) -> ObjectRef:
    kinds = {
        Fact: ObjectType.FACT,
        Decision: ObjectType.DECISION,
        Extraction: ObjectType.EXTRACTION,
    }
    return ObjectRef(type=kinds[type(obj)], id=obj.id)
