"""The study grant's annual income limit (task 12.1, ADR-0034, D8-D11): Kela's limit table and
recovery table's edges, Kela's two worked examples, Iida's file at the demo clock and the
table-driven cases of `cases/study_aid.yaml`, each to the cent with its trace.

The parameters are the reviewed rows of `corpus/parameters.yaml` as `get_parameter` serves them;
Iida's incomes are her seeded file's confirmed facts (`PersonaCaseFile`), her aid D13's months.
A case's `expected` gives the year's figures; `refused` names the reason of a refused case.
"""

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

import pytest
import yaml
from case_support import cents, fact
from pydantic import BaseModel, ConfigDict, Field
from rules_support import money, month_of, served_parameters

from raindeer.commands.corpus.seed_parameters import REFERENCE_DIR, load_seed, read_snapshot
from raindeer.domain.corpus import ExternalParameterSource
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.models import Fact
from raindeer.domain.refs import ObjectType
from raindeer.domain.statuses import FactStatus
from raindeer.domain.values import IntegerValue, Money, MoneyValue
from raindeer.engines.rules.study_aid import (
    KELA_INCOME_PAGE,
    KELA_RETURN_PAGE,
    AidStatus,
    GiveUpAction,
    IncomeBasis,
    StudyAidAssumption,
    StudyAidOverride,
    StudyAidOverrideError,
    StudyAidReason,
    StudyAidResult,
    StudyAidTrace,
    compute,
)
from raindeer.evals.rules.personas import PersonaCaseFile

CASES_FILE = Path(__file__).parent / "cases" / "study_aid.yaml"
INCOME_SNAPSHOT = "kela/opintotuki-tulot-korkeakoulu.txt"
RETURN_SNAPSHOT = "kela/opintotuki-palautus-korkeakoulu.txt"
AID = "benefits.study_aid_monthly"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


Euros = Annotated[Decimal, Field(decimal_places=2)]


class Expected(_Strict):
    refused: StudyAidReason | None = None
    aid_months: int | None = None
    limit: Euros | None = None
    counted_so_far: Euros | None = None
    estimate: Euros | None = None
    estimated: tuple[str, ...] = ()
    projection: Euros | None = None
    headroom: Euros | None = None
    excess: Euros | None = None
    recovered: tuple[str, ...] = ()
    recovered_aid: Euros | None = None
    surcharge: Euros | None = None
    recovery_total: Euros | None = None
    give_up: tuple[tuple[str, Literal["cancel", "return"]], ...] = ()
    give_up_aid: Euros | None = None
    limit_after: Euros | None = None
    assumed_unchanged: bool = False
    # Selected months' counted income, and the months that are planned (the rest of the aid
    # months are paid).
    counted: Mapping[str, Euros] | None = None
    planned: tuple[str, ...] | None = None


class Override(_Strict):
    expected_earned: Euros | None = None
    given_up: tuple[str, ...] = ()


class Case(_Strict):
    """`persona`: the persona's confirmed facts (Iida's incomes); then the year's aid, earned
    income and other income per month, in euros, as confirmed facts. `month` is the clock's."""

    id: str
    derivation: str
    persona: Literal["iida"] | None = None
    year: int
    month: str
    aid: Mapping[str, Euros] = {}
    earned: Mapping[str, Euros] = {}
    other: Mapping[str, Euros] = {}
    override: Override | None = None
    expected: Expected

    def facts(self) -> list[Fact]:
        found = [] if self.persona is None else list(PersonaCaseFile(self.persona).facts)
        for key, months in (
            (AID, self.aid),
            ("income.earned_monthly_gross", self.earned),
            ("income.other_monthly", self.other),
        ):
            found.extend(fact(key, money(amount), month=month) for month, amount in months.items())
        return found

    def compute(self) -> StudyAidResult:
        override = None
        if self.override is not None:
            expected = self.override.expected_earned
            override = StudyAidOverride(
                expected_earned=None if expected is None else money(expected),
                given_up=tuple(month_of(m) for m in self.override.given_up),
            )
        return compute(
            self.year, month_of(self.month), self.facts(), served_parameters(), override=override
        )


def _load() -> dict[str, object]:
    loaded = yaml.safe_load(CASES_FILE.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


RAW = _load()
CASES = [Case.model_validate(case) for case in RAW["cases"]]  # type: ignore[attr-defined]
COMPUTED = [c for c in CASES if c.expected.refused is None]
LIMITS: dict[int, int] = RAW["limits"]  # type: ignore[assignment]
RECOVERY_EDGES: dict[str, int] = RAW["recovery_edges"]  # type: ignore[assignment]


def by_id(case_id: str) -> Case:
    (case,) = (c for c in CASES if c.id == case_id)
    return case


def _months(texts: tuple[str, ...]) -> tuple[date, ...]:
    return tuple(month_of(t) for t in texts)


def _money_of(value: object) -> Money:
    assert isinstance(value, MoneyValue), value
    return value.value


def test_the_case_set_is_complete() -> None:
    ids = [case.id for case in CASES]
    assert len(ids) == len(set(ids))
    assert {"kela-aleksi", "kela-leevi", "iida"} <= set(ids)
    assert {c.expected.refused for c in CASES} == {None, *StudyAidReason}


# Kela's table, from the two parameters.


def _aid_in_first_months(count: int) -> Case:
    return Case(
        id=f"limit-{count}",
        derivation="the limit only",
        year=2025,
        month="2026-02",
        aid={f"2025-{m:02d}": Decimal(100) for m in range(1, count + 1)},
        expected=Expected(),
    )


@pytest.mark.parametrize(("aid_months", "limit"), sorted(LIMITS.items()))
def test_the_limit_table_comes_out_of_the_two_parameters(aid_months: int, limit: int) -> None:
    result = _aid_in_first_months(aid_months).compute()
    assert result.aid_months == aid_months
    assert result.limit == money(limit)


def test_the_limit_table_is_kelas() -> None:
    lines = read_snapshot(REFERENCE_DIR, INCOME_SNAPSHOT)
    start = lines.index("Vuosituloraja (euroa/kalenterivuosi)") + 1
    rows = lines[start : start + 24]
    kela = {int(rows[i]): int(rows[i + 1].replace(" ", "")) for i in range(0, 24, 2)}
    assert kela == LIMITS
    assert sorted(LIMITS) == list(range(1, 13))


# Kela's recovery table's edges, and the cap at the aid months.


def _with_excess(excess: str) -> Case:
    return Case(
        id=f"excess-{excess}",
        derivation="twelve aid months, limit 13416",
        year=2025,
        month="2026-02",
        aid={f"2025-{m:02d}": Decimal(100) for m in range(1, 13)},
        earned={"2025-01": Decimal(13416) + Decimal(excess)},
        expected=Expected(),
    )


@pytest.mark.parametrize(("excess", "months"), RECOVERY_EDGES.items())
def test_the_recovery_tables_edges(excess: str, months: int) -> None:
    result = _with_excess(excess).compute()
    assert result.excess == money(excess)
    assert result.recovery is not None
    assert len(result.recovery.months) == months
    # From the last aid month backwards.
    assert result.recovery.months == tuple(date(2025, 12 - i, 1) for i in range(months))
    assert result.recovery.aid == money(100 * months)


def test_the_recovery_edges_are_kelas() -> None:
    lines = read_snapshot(REFERENCE_DIR, INCOME_SNAPSHOT)
    start = lines.index("Tukikuukausia peritään takaisin") + 1
    rows = lines[start : start + 24]
    ranges = dict(zip(rows[0::2], (int(r) for r in rows[1::2]), strict=True))
    assert ranges["374,01 – 2 237,00"] == RECOVERY_EDGES["374.01"] == RECOVERY_EDGES["2237.00"]  # noqa: RUF001
    assert ranges["2 237,01 – 4 474,00"] == RECOVERY_EDGES["2237.01"]  # noqa: RUF001
    assert ranges["24 607,01 –"] == RECOVERY_EDGES["24607.01"] == 12  # noqa: RUF001


def test_recovery_is_capped_at_the_aid_months() -> None:
    result = by_id("recovery-capped-at-the-aid-months").compute()
    assert result.recovery is not None
    assert len(result.recovery.months) == result.aid_months == 3


# Every case of the table.


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_case(case: Case) -> None:
    result = case.compute()
    expected = case.expected
    assert result.year == case.year
    assert result.month == month_of(case.month)
    assert len(result.months) == 12
    assert [row.month for row in result.months] == [date(case.year, m, 1) for m in range(1, 13)]
    if expected.refused is not None:
        assert result.reason is expected.refused
        assert result.trace.reason is expected.refused
        assert result.trace.steps == ()
        assert result.limit is None and result.recovery is None and result.give_up is None
        return
    assert result.reason is None
    assert result.aid_months == expected.aid_months
    assert result.limit == money(expected.limit or 0)
    assert result.counted_so_far == money(expected.counted_so_far or 0)
    assert result.projection == money(expected.projection or 0)
    assert result.headroom == money(expected.headroom or 0)
    assert result.excess == money(expected.excess or 0)
    if expected.estimate is None:
        assert result.estimate is None
    else:
        assert result.estimate is not None
        assert result.estimate.value == money(expected.estimate)
    estimated = tuple(
        row.month
        for row in result.months
        if row.earned_basis in (IncomeBasis.ESTIMATED, IncomeBasis.EXPECTED)
    )
    assert estimated == _months(expected.estimated)

    recovery = result.recovery
    assert recovery is not None
    assert recovery.months == _months(expected.recovered)
    assert recovery.aid == money(expected.recovered_aid or 0)
    assert recovery.surcharge == money(expected.surcharge or 0)
    assert recovery.total == money(expected.recovery_total or 0)

    give_up = result.give_up
    assert give_up is not None
    assert [(m.month, m.action.value) for m in give_up.months] == [
        (month_of(m), action) for m, action in expected.give_up
    ]
    assert give_up.aid == money(expected.give_up_aid or 0)
    assert give_up.limit_after == money(expected.limit_after or 0)

    unchanged = StudyAidAssumption.PARAMETERS_ASSUMED_UNCHANGED in result.trace.assumptions
    assert unchanged is expected.assumed_unchanged
    has_estimate = bool(expected.estimated) or expected.assumed_unchanged
    assert result.provenance is (
        ProvenanceKind.ESTIMATED if has_estimate else ProvenanceKind.CALCULATED
    )
    rows = {row.month: row for row in result.months}
    for month, amount in (expected.counted or {}).items():
        assert rows[month_of(month)].counted.value == money(amount), month
    if expected.planned is not None:
        planned = tuple(m for m, row in rows.items() if row.aid_status is AidStatus.PLANNED)
        assert planned == _months(expected.planned)
        paid = {m for m, row in rows.items() if row.aid_status is AidStatus.PAID}
        assert paid.isdisjoint(planned)


# Kela's two worked examples and Iida's case, spelled out (the reviewer recomputes them).


def test_kelas_worked_example() -> None:
    result = by_id("kela-aleksi").compute()
    assert result.limit == money(20127)
    assert result.excess == money(3373)
    assert result.recovery is not None
    assert result.recovery.months == (date(2025, 12, 1), date(2025, 11, 1))
    assert result.recovery.aid == money("1054.00")
    assert result.recovery.total == money("1133.05")
    assert result.give_up is not None
    assert len(result.give_up.months) == 2
    assert result.give_up.aid == money("558.00")
    assert result.give_up.limit_after == money(24601)


def test_kelas_second_example_leevi() -> None:
    result = by_id("kela-leevi").compute()
    assert result.give_up is not None
    assert len(result.give_up.months) == 2
    assert result.give_up.limit_after == money(24601)


def test_iidas_case() -> None:
    result = by_id("iida").compute()
    assert result.counted_so_far == money("18400.00")
    assert result.estimate is not None and result.estimate.value == money("3000.00")
    assert result.projection == money("27400.00")
    assert result.limit == money(22364)
    assert result.headroom == money("4338.00")
    assert result.excess == money("5036.00")
    assert result.recovery is not None
    assert len(result.recovery.months) == 3
    assert result.recovery.aid == money("1726.14")
    assert result.recovery.surcharge == money("129.46")
    assert result.recovery.total == money("1855.60")
    assert result.give_up is not None
    assert [(m.month, m.action) for m in result.give_up.months] == [
        (date(2026, 12, 1), GiveUpAction.CANCEL),
        (date(2026, 11, 1), GiveUpAction.CANCEL),
        (date(2026, 10, 1), GiveUpAction.RETURN),
    ]
    assert result.give_up.limit_after == money(29075)


def test_iidas_months_show_where_each_value_comes_from() -> None:
    rows = {row.month: row for row in by_id("iida").compute().months}
    january = rows[date(2026, 1, 1)]
    assert january.earned_basis is IncomeBasis.CONFIRMED
    assert january.earned.value == money(1520)
    assert january.earned.provenance is ProvenanceKind.DOCUMENT
    assert january.other.value == money("575.38")
    assert january.other.provenance is ProvenanceKind.DOCUMENT
    assert january.aid.value == money("575.38")
    assert january.aid.provenance is ProvenanceKind.USER
    assert january.aid_status is AidStatus.PAID
    assert january.counted.provenance is ProvenanceKind.CALCULATED
    assert {ref.type for ref in january.counted.sources} == {ObjectType.FACT}
    assert len(january.counted.sources) == 3
    # September: the Kela rows only, no earned income: none counted.
    september = rows[date(2026, 9, 1)]
    assert september.earned_basis is IncomeBasis.NOT_RECORDED
    assert september.earned.value == Money.zero()
    assert september.earned.provenance is ProvenanceKind.UNKNOWN
    assert september.counted.value == Money.zero()
    # October, the clock's month: estimated at August's pay, and paid.
    october = rows[date(2026, 10, 1)]
    assert october.earned_basis is IncomeBasis.ESTIMATED
    assert october.earned.provenance is ProvenanceKind.ESTIMATED
    assert october.counted.provenance is ProvenanceKind.ESTIMATED
    assert october.aid_status is AidStatus.PAID
    assert rows[date(2026, 11, 1)].aid_status is AidStatus.PLANNED
    # June: no aid.
    june = rows[date(2026, 6, 1)]
    assert june.aid_status is None
    assert june.aid.value == Money.zero()


def test_the_estimate_cites_the_month_it_comes_from() -> None:
    case = by_id("iida")
    facts = case.facts()
    result = compute(2026, date(2026, 10, 1), facts, served_parameters())
    assert result.estimate is not None
    assert result.estimate.provenance is ProvenanceKind.DOCUMENT
    (source,) = result.estimate.sources
    august = next(
        f
        for f in facts
        if f.key == "income.earned_monthly_gross"
        and f.status is FactStatus.CONFIRMED
        and f.valid_from == date(2026, 8, 1)
    )
    assert (source.type, source.id) == (ObjectType.FACT, august.id)
    # The estimated months show the estimate, with the same source.
    october = next(row for row in result.months if row.month == date(2026, 10, 1))
    assert october.earned.sources == (source,)


def test_the_preview_marks_its_expected_months_and_given_up_months() -> None:
    lower = by_id("iida-preview-lower-autumn-pay").compute()
    rows = {row.month: row for row in lower.months}
    assert rows[date(2026, 10, 1)].earned_basis is IncomeBasis.EXPECTED
    assert rows[date(2026, 9, 1)].earned_basis is IncomeBasis.NOT_RECORDED
    given_up = by_id("iida-preview-two-months-given-up").compute()
    marked = {row.month for row in given_up.months if row.given_up}
    assert marked == {date(2026, 11, 1), date(2026, 12, 1)}


def test_a_given_up_month_must_be_an_aid_month_of_the_year() -> None:
    case = by_id("iida")
    for month in (date(2026, 6, 1), date(2025, 12, 1)):
        with pytest.raises(StudyAidOverrideError, match="not an aid month"):
            compute(
                2026,
                date(2026, 10, 1),
                case.facts(),
                served_parameters(),
                override=StudyAidOverride(given_up=(month,)),
            )


def test_an_override_is_whole_months_and_not_negative() -> None:
    with pytest.raises(ValueError, match="first day"):
        StudyAidOverride(given_up=(date(2026, 12, 2),))
    with pytest.raises(ValueError, match="negative"):
        StudyAidOverride(expected_earned=Money(cents=-1))


def test_only_confirmed_facts_count() -> None:
    case = by_id("within-the-limit")
    proposed = fact(
        "income.earned_monthly_gross",
        cents("9000.00"),
        month="2026-05",
        status=FactStatus.PROPOSED,
    )
    plain = case.compute()
    with_proposed = compute(2026, date(2026, 10, 1), [*case.facts(), proposed], served_parameters())
    assert with_proposed.projection == plain.projection


# The trace.

STEPS = [
    "study_aid.aid_months",
    "study_aid.limit",
    "study_aid.counted_so_far",
    "study_aid.estimate",
    "study_aid.projection",
    "study_aid.headroom",
    "study_aid.excess",
    "study_aid.months_recovered",
    "study_aid.recovered_aid",
    "study_aid.surcharge",
    "study_aid.recovery_total",
    "study_aid.months_to_give_up",
    "study_aid.limit_after",
]


def test_the_steps_and_their_results() -> None:
    trace = by_id("iida").compute().trace
    assert [step.code for step in trace.steps] == STEPS
    assert trace.step("study_aid.aid_months").result == IntegerValue(value=8)
    assert _money_of(trace.step("study_aid.limit").result) == money(22364)
    assert [p.name for p in trace.step("study_aid.limit").parameters] == [
        "study_aid.aid_month_limit",
        "study_aid.other_month_limit",
    ]
    assert _money_of(trace.step("study_aid.counted_so_far").result) == money(18400)
    assert _money_of(trace.step("study_aid.estimate").result) == money(3000)
    assert _money_of(trace.step("study_aid.projection").result) == money(27400)
    assert _money_of(trace.step("study_aid.headroom").result) == money(4338)
    assert [p.name for p in trace.step("study_aid.headroom").parameters] == [
        "study_aid.limit_tolerance"
    ]
    assert _money_of(trace.step("study_aid.excess").result) == money(5036)
    assert trace.step("study_aid.months_recovered").result == IntegerValue(value=3)
    assert _money_of(trace.step("study_aid.recovered_aid").result) == money("1726.14")
    assert _money_of(trace.step("study_aid.surcharge").result) == money("129.46")
    assert [p.name for p in trace.step("study_aid.surcharge").parameters] == [
        "study_aid.recovery_surcharge"
    ]
    assert _money_of(trace.step("study_aid.recovery_total").result) == money("1855.60")
    assert trace.step("study_aid.months_to_give_up").result == IntegerValue(value=3)
    assert _money_of(trace.step("study_aid.limit_after").result) == money(29075)
    counted = trace.step("study_aid.counted_so_far").inputs
    assert [i.name for i in counted] == [f"counted.2026_{m:02d}" for m in range(1, 10)]
    assert all(i.sources or i.value == MoneyValue(value=Money.zero()) for i in counted)


def test_without_estimated_months_there_is_no_estimate_step() -> None:
    trace = by_id("kela-aleksi").compute().trace
    assert [step.code for step in trace.steps] == [s for s in STEPS if s != "study_aid.estimate"]


@pytest.mark.parametrize("case", COMPUTED, ids=lambda c: c.id)
def test_every_step_cites_one_of_the_two_snapshots(case: Case) -> None:
    trace = case.compute().trace
    cited: set[str] = set()
    for step in trace.steps:
        assert step.rules, step.code
        for rule in step.rules:
            assert isinstance(rule, ExternalParameterSource), step.code
            assert rule.snapshot in {INCOME_SNAPSHOT, RETURN_SNAPSHOT}, step.code
            cited.add(rule.snapshot)
        for parameter in step.parameters:
            assert parameter.source == KELA_INCOME_PAGE, parameter.name
    assert cited == {INCOME_SNAPSHOT, RETURN_SNAPSHOT}
    assert trace.step("study_aid.months_to_give_up").rules == (KELA_RETURN_PAGE,)


def test_the_income_page_is_the_parameters_source() -> None:
    sources = {
        entry.name: entry.source
        for entry in load_seed().parameters
        if entry.name.startswith("study_aid.")
    }
    assert set(sources) == {
        "study_aid.aid_month_limit",
        "study_aid.other_month_limit",
        "study_aid.limit_tolerance",
        "study_aid.recovery_surcharge",
    }
    for source in sources.values():
        assert (
            ExternalParameterSource.model_validate(source.model_dump(exclude={"under"}))
            == KELA_INCOME_PAGE
        )
    assert KELA_RETURN_PAGE.snapshot == RETURN_SNAPSHOT
    assert read_snapshot(REFERENCE_DIR, RETURN_SNAPSHOT)


def test_the_assumptions_are_listed() -> None:
    iida = by_id("iida").compute().trace
    assert iida.assumptions == tuple(sorted(iida.assumptions))
    assert set(iida.assumptions) == {
        StudyAidAssumption.EARNED_INCOME_ESTIMATED,
        StudyAidAssumption.MISSING_EARNED_INCOME_COUNTED_AS_NONE,
        StudyAidAssumption.NO_INCOME_FROM_ABROAD,
        StudyAidAssumption.STUDIES_ALL_YEAR,
    }
    past = by_id("kela-aleksi").compute().trace
    assert set(past.assumptions) == {
        StudyAidAssumption.MISSING_EARNED_INCOME_COUNTED_AS_NONE,
        StudyAidAssumption.NO_INCOME_FROM_ABROAD,
        StudyAidAssumption.STUDIES_ALL_YEAR,
    }


def test_a_trace_round_trips_through_json() -> None:
    result = by_id("iida").compute()
    assert StudyAidTrace.model_validate(result.trace.to_json()) == result.trace
    assert StudyAidResult.model_validate(result.model_dump(mode="json")) == result


def test_a_refusal_still_shows_the_years_months() -> None:
    result = by_id("no-aid-month").compute()
    rows = {row.month: row for row in result.months}
    assert rows[date(2026, 1, 1)].counted.value == money(1000)
    assert result.counted_so_far == money(1000)
    # October to December estimated at January's pay.
    assert result.projection == money(4000)
    assert result.aid_months == 0
