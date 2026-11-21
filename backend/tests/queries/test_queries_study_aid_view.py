"""The study aid view built from the engine's result, without a database (ADR-0034): the
provenance of each figure and the trace as served. The HTTP behaviour is in
test_queries_study_aid.py. TEST values: 12 aid months of 100,00 EUR in 2026, earned income
1 500,00 in January to August, the clock in September."""

from datetime import UTC, date, datetime

from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.ids import new_id
from raindeer.domain.models import Fact
from raindeer.domain.statuses import FactStatus
from raindeer.domain.values import Money, MoneyValue
from raindeer.engines.rules import study_aid
from raindeer.evals.rules.support import served_parameters
from raindeer.intake.facts import month_bounds
from raindeer.queries.study_aid import result_view, step_provenances

AT = datetime(2026, 9, 29, 10, tzinfo=UTC)
CALCULATED, ESTIMATED = ProvenanceKind.CALCULATED, ProvenanceKind.ESTIMATED


def _fact(key: str, month: int, euros: int) -> Fact:
    first, last = month_bounds(date(2026, month, 1))
    return Fact(
        id=new_id(),
        user_id=new_id(),
        origin_event_id=new_id(),
        created_at=AT,
        updated_at=AT,
        key=key,
        value=MoneyValue(value=Money(cents=euros * 100)),
        valid_from=first,
        valid_to=last,
        status=FactStatus.CONFIRMED,
        source_type=ProvenanceKind.USER,
    )


def _compute(aid: bool = True) -> study_aid.StudyAidResult:
    facts = [_fact("income.earned_monthly_gross", m, 1500) for m in range(1, 9)]
    if aid:
        facts += [_fact(study_aid.AID, m, 100) for m in range(1, 13)]
    return study_aid.compute(2026, date(2026, 9, 1), facts, served_parameters())


def test_the_estimate_and_what_follows_it_are_estimated_the_recorded_figures_are_not() -> None:
    shown = step_provenances(_compute())

    for code in ("aid_months", "limit", "counted_so_far", "headroom"):
        assert shown[f"study_aid.{code}"] is CALCULATED, code
    for code in ("estimate", "projection", "excess", "recovery_total", "limit_after"):
        assert shown[f"study_aid.{code}"] is ESTIMATED, code


def test_the_view_serves_the_engines_figures_and_every_step() -> None:
    result = _compute()

    view = result_view(result)

    assert view.limit is not None and view.limit.value == Money(cents=1_341_600)
    assert view.estimate is not None and view.estimate.provenance is ESTIMATED
    assert view.recovery is not None and view.recovery.total.value == Money(cents=32_250)
    assert view.give_up is not None and view.give_up.limit_after.value == Money(cents=1_789_000)
    assert [s.code for s in view.trace.steps] == [s.code for s in result.trace.steps]
    assert len(view.months) == 12
    assert view.months[8].earned_basis is study_aid.IncomeBasis.ESTIMATED


def test_a_year_without_aid_months_is_served_with_its_months_and_no_figures() -> None:
    view = result_view(_compute(aid=False))

    assert view.trace.reason is study_aid.StudyAidReason.NO_AID_MONTHS
    assert (view.limit, view.recovery, view.give_up, view.trace.steps) == (None, None, None, [])
    assert view.projection.provenance is ESTIMATED
    assert len(view.months) == 12
