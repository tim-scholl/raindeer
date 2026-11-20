"""The benefit view's trace: the engine's trace as typed view models, without a database (the
HTTP side is tests/queries/test_queries_benefits_http.py). TEST values."""

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from raindeer.domain.corpus import (
    CorpusParameterSource,
    ExternalParameterSource,
    Language,
    ParameterSource,
    ParameterUnit,
    SectionVersion,
)
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import BenefitCode
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.values import Money, MoneyValue
from raindeer.engines.rules.inputs import Assumption
from raindeer.engines.rules.params import RuleParameter
from raindeer.engines.rules.trace import (
    ReasonCode,
    StatuteCitation,
    Trace,
    TraceInput,
    TraceStep,
)
from raindeer.queries.benefits import (
    BenefitCard,
    BenefitItem,
    BenefitsView,
    TraceStatute,
    citation_keys,
    served_version_id,
    trace_view,
)

EXAMPLES = Path(__file__).resolve().parents[3] / "docs" / "api" / "examples"
MONTH = date(2026, 10, 1)
SECTION_VERSION = uuid5(NAMESPACE_URL, "raindeer-test:938/2014:7")
RULE_VERSION = uuid5(NAMESPACE_URL, "raindeer-test:938/2014:9")
EXTERNAL = ExternalParameterSource(
    title="TEST Kela page",
    url="https://example.test/kela",
    published=date(2026, 9, 26),
    read_on=date(2026, 10, 2),
    snapshot="kela/test-page.txt",
)
FACT = ObjectRef(type=ObjectType.FACT, id=new_id())


def _parameter(source: ParameterSource, *, assumed: bool = False) -> RuleParameter:
    return RuleParameter(
        name="housing_allowance.basic_deductible",
        value=Decimal("761.00"),
        unit=ParameterUnit.EUR,
        valid_from=date(2026, 1, 1),
        valid_to=date(2026, 12, 31),
        source=source,
        assumed_unchanged=assumed,
    )


def _trace(*, assumed: bool = False, steps: bool = True) -> Trace:
    step = TraceStep(
        code="housing_allowance.accepted_costs",
        inputs=(
            TraceInput(
                name="rent",
                value=MoneyValue(value=Money(cents=78_000)),
                provenance=ProvenanceKind.DOCUMENT,
                sources=(FACT,),
            ),
        ),
        parameters=(
            _parameter(CorpusParameterSource(section_version_id=SECTION_VERSION), assumed=assumed),
            _parameter(EXTERNAL),
        ),
        rules=(StatuteCitation(statute_id="938/2014", section_key="9", subsection=2), EXTERNAL),
        result=MoneyValue(value=Money(cents=51_200)),
    )
    return Trace(
        benefit=BenefitCode.HOUSING_ALLOWANCE,
        month=MONTH,
        rules_version="TEST",
        tables_version="TEST",
        steps=(step,) if steps else (),
        assumptions=(Assumption.NO_ASSETS,),
        reason=None if steps else ReasonCode.MISSING_FACT,
    )


def _dump(trace: Trace, resolved: dict[tuple[str, str, date], UUID] | None = None) -> Any:
    found = {("938/2014", "9", MONTH): RULE_VERSION} if resolved is None else resolved
    return trace_view(trace, found).model_dump(mode="json")


def test_the_steps_keep_their_inputs_and_result() -> None:
    view = _dump(_trace())

    assert view["month"] == "2026-10-01"
    assert view["assumptions"] == ["no_assets"]
    assert view["reason"] is None
    (step,) = view["steps"]
    assert step["code"] == "housing_allowance.accepted_costs"
    assert step["inputs"] == [
        {
            "name": "rent",
            "value": {
                "value": {"type": "money", "value": {"cents": 78_000, "currency": "EUR"}},
                "provenance": "document",
            },
            "sources": [{"type": "fact", "id": str(FACT.id)}],
        }
    ]
    assert step["result"] == {
        "value": {"type": "money", "value": {"cents": 51_200, "currency": "EUR"}},
        "provenance": "calculated",
    }


def test_a_parameter_cites_a_section_version_or_an_external_source() -> None:
    corpus, external = _dump(_trace())["steps"][0]["parameters"]

    assert corpus["source"] == {"kind": "corpus", "section_version_id": str(SECTION_VERSION)}
    assert corpus["value"] == "761.00" and corpus["unit"] == "eur"
    assert corpus["assumed_unchanged"] is False
    # The snapshot path is the repository's, not the user's: it isn't served.
    assert external["source"] == {
        "kind": "external",
        "title": "TEST Kela page",
        "url": "https://example.test/kela",
        "page_url": None,
        "published": "2026-09-26",
        "read_on": "2026-10-02",
    }


def test_a_finlex_open_data_source_links_people_to_its_page_on_finlex_fi() -> None:
    finlex = EXTERNAL.model_copy(
        update={
            "url": "https://opendata.finlex.fi/finlex/avoindata/v1/akn/fi/act/"
            "statute-consolidated/2002/1290/fin@20260629"
        }
    )
    trace = _trace()
    step = trace.steps[0].model_copy(update={"rules": (finlex,)})
    (rule,) = _dump(trace.model_copy(update={"steps": (step,)}))["steps"][0]["rules"]

    # The stored source stays the API's; the page is what a person can read.
    assert rule["url"] == finlex.url
    assert rule["page_url"] == "https://www.finlex.fi/fi/lainsaadanto/2002/1290"


def test_a_statute_rule_carries_the_section_version_in_force() -> None:
    statute, external = _dump(_trace())["steps"][0]["rules"]

    assert statute == {
        "kind": "corpus",
        "statute_id": "938/2014",
        "section_key": "9",
        "subsection": 2,
        "section_version_id": str(RULE_VERSION),
    }
    assert external["kind"] == "external" and "snapshot" not in external


def test_a_statute_rule_the_corpus_lacks_has_no_section_version() -> None:
    statute, _ = _dump(_trace(), resolved={})["steps"][0]["rules"]

    assert statute["section_version_id"] is None and statute["section_key"] == "9"


def test_the_citations_to_resolve_are_the_statute_rules_by_the_traces_month() -> None:
    assert citation_keys(_trace()) == {("938/2014", "9", MONTH)}
    assert citation_keys(_trace(steps=False)) == set()


def test_an_assumed_parameter_makes_the_step_an_estimate() -> None:
    (step,) = _dump(_trace(assumed=True))["steps"]

    assert step["parameters"][0]["assumed_unchanged"] is True
    assert step["result"]["provenance"] == "estimated"


def _step(code: str, *parameters: RuleParameter, cents: int = 1_000) -> TraceStep:
    return TraceStep(
        code=code,
        inputs=(),
        parameters=parameters,
        rules=(StatuteCitation(statute_id="938/2014", section_key="9"),),
        result=MoneyValue(value=Money(cents=cents)),
    )


def _provenances(trace: Trace) -> list[str]:
    return [step["result"]["provenance"] for step in _dump(trace)["steps"]]


def _with(steps: tuple[TraceStep, ...], *assumptions: Assumption, month: date = MONTH) -> Trace:
    return Trace(
        benefit=BenefitCode.HOUSING_ALLOWANCE,
        month=month,
        rules_version="TEST",
        tables_version="TEST",
        steps=steps,
        assumptions=tuple(sorted(assumptions)),
    )


def test_a_step_resting_on_an_estimate_is_one() -> None:
    # Step 1 reads the assumed parameter; step 2 reads none but works on step 1's result.
    steps = (
        _step("housing_allowance.first"),
        _step("housing_allowance.second", _parameter(EXTERNAL, assumed=True)),
        _step("housing_allowance.third"),
    )

    assert _provenances(_with(steps)) == ["calculated", "estimated", "estimated"]


def test_the_amount_step_is_an_estimate_when_the_trace_says_parameters_were_assumed() -> None:
    steps = (_step("housing_allowance.first"), _step("housing_allowance.amount"))

    assert _provenances(_with(steps)) == ["calculated", "calculated"]
    assumed = _with(steps, Assumption.PARAMETERS_ASSUMED_UNCHANGED)
    assert _provenances(assumed) == ["calculated", "estimated"]


def test_a_carried_forward_housing_norm_is_an_estimate_though_it_reads_no_parameter() -> None:
    # No table for 2030: the latest year's norm is carried forward (D15).
    steps = (
        _step("toimeentulotuki.basic_amount_adults"),
        _step("toimeentulotuki.housing_norm"),
        _step("toimeentulotuki.amount"),
    )
    carried = _with(steps, Assumption.PARAMETERS_ASSUMED_UNCHANGED, month=date(2030, 3, 1))

    assert _provenances(carried) == ["calculated", "estimated", "estimated"]
    # The same steps in a year the table covers: only the amount step follows the assumption.
    covered = _with(steps, Assumption.PARAMETERS_ASSUMED_UNCHANGED, month=date(2026, 3, 1))
    assert _provenances(covered) == ["calculated", "calculated", "estimated"]


def _version(
    valid_from: date, valid_to: date | None = None, *, temporary: bool = False
) -> SectionVersion:
    return SectionVersion(
        id=new_id(),
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        updated_at=datetime(2026, 1, 1, tzinfo=UTC),
        section_id=new_id(),
        language=Language.FIN,
        original_version="20250001",
        heading=None,
        chapter_heading=None,
        subsections=("TEST",),
        content_hash="0" * 64,
        valid_from=valid_from,
        valid_to=valid_to,
        temporary=temporary,
    )


def test_a_section_version_is_the_one_in_force_that_month() -> None:
    old = _version(date(2015, 1, 1), date(2026, 1, 1))
    current = _version(date(2026, 1, 1))

    assert served_version_id([old, current], date(2026, 10, 1), "938/2014 9") == current.id
    assert served_version_id([old, current], date(2025, 10, 1), "938/2014 9") == old.id
    assert served_version_id([old], date(2026, 10, 1), "938/2014 9") is None
    assert served_version_id([], date(2026, 10, 1), "938/2014 9") is None


def test_a_temporary_wording_running_that_month_is_served_over_the_permanent_one() -> None:
    permanent = _version(date(2015, 1, 1))
    temporary = _version(date(2026, 3, 1), date(2026, 12, 1), temporary=True)

    assert served_version_id([permanent, temporary], date(2026, 10, 1), "x") == temporary.id
    assert served_version_id([permanent, temporary], date(2027, 1, 1), "x") == permanent.id


def test_overlapping_wordings_resolve_to_none_instead_of_failing() -> None:
    first, second = _version(date(2015, 1, 1)), _version(date(2020, 1, 1))

    assert served_version_id([first, second], date(2026, 10, 1), "938/2014 9") is None


def test_a_refusal_has_its_reason_and_no_steps() -> None:
    view = _dump(_trace(steps=False))

    assert (view["steps"], view["reason"]) == ([], "missing_fact")


def test_the_example_is_aleksis_three_benefits_with_traces_and_a_differing_reproduction() -> None:
    raw = (EXAMPLES / "benefits-seeded.json").read_text(encoding="utf-8")
    items = {b.benefit_code: b for b in BenefitsView.model_validate_json(raw).benefits}

    assert set(items) == set(BenefitCode) - {BenefitCode.OTHER}
    assert all(b.trace is not None and b.trace.steps for b in items.values())
    housing = items[BenefitCode.HOUSING_ALLOWANCE].reproduction
    assert housing is not None and housing.differs
    daily = items[BenefitCode.YLEISTUKI].reproduction
    assert daily is not None and daily.per_day and not daily.differs
    # Every statute rule of the example names a section version (made-up ids).
    statutes = [
        rule
        for b in items.values()
        if b.trace is not None
        for step in b.trace.steps
        for rule in step.rules
        if isinstance(rule, TraceStatute)
    ]
    assert statutes and all(rule.section_version_id is not None for rule in statutes)


def test_the_agents_benefit_card_keeps_the_fields_it_had_before_traces() -> None:
    # `list_benefits` shows the model no trace: its output is unchanged (D18).
    assert list(BenefitCard.model_fields) == [
        "id",
        "benefit_code",
        "status",
        "amount_monthly",
        "period",
        "basis",
        "rules_version",
        "latest_decision",
        "updated_at",
    ]
    assert set(BenefitItem.model_fields) - set(BenefitCard.model_fields) == {
        "trace",
        "missing",
        "reproduction",
    }
