"""`RuleParameters` from `corpus/parameters.yaml` without a database, and `MonthInputs` from a
case's plain fields: what the rules tests (tasks 6.4-6.6) and the rules eval (task 6.14) compute
on.

The seed's reviewed entries are turned into `ServedParameter`s as `get_parameter` would serve
them. A corpus source names a statute and section in the YAML, not a section version; here it
gets a stable made-up id (uuid5 of statute and section), which only the tests and the eval see.
Every period of every parameter is passed in, so `RuleParameters.for_month` picks the one in force
or, after the last period, carries the last one forward (D15), as the command does.
"""

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from functools import cache
from typing import Final
from uuid import NAMESPACE_URL, uuid5

from raindeer.commands.corpus.seed_parameters import CorpusSourceEntry, load_seed
from raindeer.domain.corpus import (
    CorpusParameterSource,
    ExternalParameterSource,
    ParameterSource,
    ServedParameter,
)
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.values import Money
from raindeer.engines.rules.inputs import (
    Earner,
    IncomeComponent,
    IncomeKind,
    InputValue,
    MonthInputs,
)
from raindeer.engines.rules.params import RuleParameters

# The uuid5 name prefix of the made-up ids the tests and the eval give TEST objects; the
# committed API examples were built with it, so it stays.
TEST_ID_PREFIX: Final = "raindeer-test"


def made_up_corpus_source(statute: str, section: str) -> CorpusParameterSource:
    return CorpusParameterSource(
        section_version_id=uuid5(NAMESPACE_URL, f"{TEST_ID_PREFIX}:{statute}:{section}")
    )


@cache
def served_parameters() -> tuple[ServedParameter, ...]:
    served = []
    for entry in load_seed().parameters:
        if entry.reviewed_by is None or entry.reviewed_on is None:
            continue
        source: ParameterSource
        if isinstance(entry.source, CorpusSourceEntry):
            source = made_up_corpus_source(entry.source.statute, entry.source.section)
        else:
            source = ExternalParameterSource.model_validate(
                entry.source.model_dump(exclude={"under"})
            )
        served.append(
            ServedParameter(
                name=entry.name,
                value=entry.value,
                unit=entry.unit,
                valid_from=entry.valid_from,
                valid_to=entry.valid_to,
                source=source,
                source_quote=entry.quote,
                reviewed_by=entry.reviewed_by,
                reviewed_on=entry.reviewed_on,
            )
        )
    return tuple(served)


def rule_parameters(month: date) -> RuleParameters:
    return RuleParameters.for_month(month, served_parameters())


def month_of(text: str) -> date:
    """`2026-11` → 1.11.2026."""
    year, month = text.split("-")
    return date(int(year), int(month), 1)


def money(amount: float | str | Decimal) -> Money:
    """Euros as written in a case file (at most cents) → Money."""
    cents = Decimal(str(amount)) * 100
    if cents != cents.to_integral_value():
        raise ValueError(f"more than cents: {amount!r}")
    return Money(cents=int(cents))


def given[T](value: T) -> InputValue[T]:
    return InputValue[T](value=value, provenance=ProvenanceKind.USER)


def month_inputs(
    *,
    month: str,
    municipality: str,
    adults: int,
    children: int,
    rent: float | Decimal,
    water_separately: bool,
    heating_separately: bool,
    gross_income: Mapping[str, float | Decimal] | None = None,
    others_income: Mapping[str, float | Decimal] | None = None,
) -> MonthInputs:
    """`gross_income` is the applicant's (`wages`, `yleistuki`, `other`), `others_income` the
    other household members'."""
    income = [
        IncomeComponent(
            kind=IncomeKind(kind),
            earner=earner,
            amount=money(amount),
            provenance=ProvenanceKind.USER,
        )
        for earner, components in (
            (Earner.APPLICANT, gross_income or {}),
            (Earner.OTHER_MEMBERS, others_income or {}),
        )
        for kind, amount in components.items()
    ]
    return MonthInputs(
        month=month_of(month),
        municipality=given(municipality),
        adults=given(adults),
        children=given(children),
        rent=given(money(rent)),
        utilities=given(Money.zero()),
        water_paid_separately=given(water_separately),
        heating_paid_separately=given(heating_separately),
        income=tuple(income),
    )
