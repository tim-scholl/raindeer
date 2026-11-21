"""GET /v1/study-aid and POST /v1/study-aid/preview: the study grant's annual income limit for one
calendar year, computed on read by the study aid engine (ADR-0034, 4; phase 12).

Neither writes nor records an event. The view applies only to a student (`situation.main` is
`student`): anyone else gets `applies: false` and the reason. For a student the result always
carries the twelve months; the figures (limit, recovery, months to give up) are missing, with the
reason, when no month of the year has aid or the year has no reviewed parameters. The preview
takes the expected monthly pay for the estimated months and the months to give up; it refuses
with a 422's `loc` and `type` (as the scenario preview does) pay that no month would use and a
month given up that has no aid.

Provenance of a figure: `estimated` when it rests on an estimated month (the projection and what
follows it) or on parameters carried past their period (the limit and what follows it), else
`calculated`; each month's values carry the facts' own provenance.
"""

from datetime import date
from enum import StrEnum
from typing import Annotated, Self

from pydantic import Field, model_validator

from raindeer.commands._benefits import is_student, study_aid_result
from raindeer.db.repositories import FactRepository
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.refs import ObjectRef
from raindeer.domain.statuses import FactStatus
from raindeer.domain.values import Money
from raindeer.engines.deadlines.calendar import FIRST_YEAR, LAST_YEAR
from raindeer.engines.deadlines.rules import STUDY_AID_RETURN, fixed_due_date
from raindeer.engines.rules import study_aid
from raindeer.engines.rules.case_inputs import CaseFile
from raindeer.engines.rules.inputs import InputValue
from raindeer.queries._view import Sourced, ViewContext, ViewModel
from raindeer.queries.benefits import TraceStepView, _step_view

_P = "study_aid"
# Steps that rest on an estimated month, and steps that rest on the limit (and so on its
# parameters); a step is `estimated` when it is in the set its reason applies to.
_ON_ESTIMATE = frozenset(
    f"{_P}.{code}"
    for code in (
        "estimate",
        "projection",
        "excess",
        "months_recovered",
        "recovered_aid",
        "surcharge",
        "recovery_total",
        "months_to_give_up",
        "limit_after",
    )
)
_ON_LIMIT = frozenset(
    f"{_P}.{code}"
    for code in (
        "limit",
        "headroom",
        "excess",
        "months_recovered",
        "recovered_aid",
        "surcharge",
        "recovery_total",
        "months_to_give_up",
        "limit_after",
    )
)


class StudyAidViewReason(StrEnum):
    """Why the view has no limit: the card doesn't apply, or the engine's reason."""

    NOT_A_STUDENT = "not_a_student"
    NO_AID_MONTHS = "no_aid_months"
    MISSING_PARAMETER = "missing_parameter"


class StudyAidMonthView(ViewModel):
    """One payment month. `*_fact` is the fact a value was read from (for an estimated month's
    pay, the month it is estimated from); None when none was recorded."""

    month: date
    earned: Sourced[Money]
    earned_basis: study_aid.IncomeBasis
    earned_fact: ObjectRef | None
    other: Sourced[Money]
    other_fact: ObjectRef | None
    aid: Sourced[Money]
    aid_fact: ObjectRef | None
    # None: no aid that month.
    aid_status: study_aid.AidStatus | None
    # Given up in a preview.
    given_up: bool
    counted: Sourced[Money]


class RecoveryView(ViewModel):
    """What Kela would recover: the months, latest first, their aid and the surcharge."""

    months: list[date]
    aid: Sourced[Money]
    surcharge: Sourced[Money]
    total: Sourced[Money]


class GiveUpMonthView(ViewModel):
    month: date
    aid: Money
    action: study_aid.GiveUpAction


class GiveUpView(ViewModel):
    """The fewest months to cancel or return, in the order to pick them, and the limit after."""

    months: list[GiveUpMonthView]
    aid: Money
    limit_after: Sourced[Money]


class StudyAidTraceView(ViewModel):
    year: int
    month: date
    rules_version: str
    # Empty when the engine refused to compute (`reason`).
    steps: list[TraceStepView]
    # i18n keys of the documented assumptions that applied.
    assumptions: list[study_aid.StudyAidAssumption]
    reason: study_aid.StudyAidReason | None


class StudyAidResultView(ViewModel):
    """The year at the clock's month. The figures are None exactly when the trace has a reason."""

    month: date
    months: list[StudyAidMonthView]
    aid_months: int
    counted_so_far: Sourced[Money]
    # The monthly pay of the estimated months; None when no month is estimated.
    estimate: Sourced[Money] | None
    projection: Sourced[Money]
    limit: Sourced[Money] | None
    tolerance: Sourced[Money] | None
    headroom: Sourced[Money] | None
    excess: Sourced[Money] | None
    recovery: RecoveryView | None
    give_up: GiveUpView | None
    provenance: ProvenanceKind
    trace: StudyAidTraceView


class StudyAidView(ViewModel):
    today: date
    year: int
    applies: bool
    # None when the figures are there.
    reason: StudyAidViewReason | None
    # The date aid of `year` can still be returned by: the deadline table's
    # `study_aid.voluntary_return`, 30 April of the next year.
    return_by: date
    # None for someone the card doesn't apply to.
    result: StudyAidResultView | None


class StudyAidPreviewRequest(ViewModel):
    """A what-if: the expected monthly pay for the months estimated, and aid months given up.
    Without either, the preview is the view."""

    year: Annotated[int | None, Field(ge=FIRST_YEAR, le=LAST_YEAR - 1)] = None
    expected_earned: Money | None = None
    given_up: Annotated[list[date], Field(max_length=12)] = Field(default_factory=list)

    @model_validator(mode="after")
    def _possible(self) -> Self:
        if self.expected_earned is not None and self.expected_earned < Money.zero():
            raise ValueError("the expected pay can't be negative")
        if any(m.day != 1 for m in self.given_up):
            raise ValueError("a month given up is the first day of a month")
        if len(set(self.given_up)) != len(self.given_up):
            raise ValueError("a month is given up once")
        return self


class StudyAidRequestError(ValueError):
    """A preview the engine refuses; `loc` (below `body`) and `type` as in a 422's detail, with
    no input value."""

    def __init__(self, loc: list[str], type: str) -> None:
        super().__init__(f"{'.'.join(loc)}: {type}")
        self.loc = loc
        self.type = type


def _sourced(value: InputValue[Money]) -> Sourced[Money]:
    return Sourced[Money](value=value.value, provenance=value.provenance)


def _first(value: InputValue[Money]) -> ObjectRef | None:
    return value.sources[0] if value.sources else None


def _month_view(row: study_aid.StudyAidMonth) -> StudyAidMonthView:
    return StudyAidMonthView(
        month=row.month,
        earned=_sourced(row.earned),
        earned_basis=row.earned_basis,
        earned_fact=_first(row.earned),
        other=_sourced(row.other),
        other_fact=_first(row.other),
        aid=_sourced(row.aid),
        aid_fact=_first(row.aid),
        aid_status=row.aid_status,
        given_up=row.given_up,
        counted=_sourced(row.counted),
    )


def step_provenances(result: study_aid.StudyAidResult) -> dict[str, ProvenanceKind]:
    """Whether each step's result is calculated or an estimate (module docstring)."""
    trace = result.trace
    on_estimate = any(m.counted.provenance is ProvenanceKind.ESTIMATED for m in result.months)
    assumed = study_aid.StudyAidAssumption.PARAMETERS_ASSUMED_UNCHANGED in trace.assumptions
    return {
        step.code: ProvenanceKind.ESTIMATED
        if (on_estimate and step.code in _ON_ESTIMATE) or (assumed and step.code in _ON_LIMIT)
        else ProvenanceKind.CALCULATED
        for step in trace.steps
    }


def result_view(result: study_aid.StudyAidResult) -> StudyAidResultView:
    shown = step_provenances(result)

    def money(amount: Money, code: str, default: ProvenanceKind) -> Sourced[Money]:
        return Sourced[Money](value=amount, provenance=shown.get(f"{_P}.{code}", default))

    calculated = ProvenanceKind.CALCULATED
    estimated = result.provenance is ProvenanceKind.ESTIMATED
    recovery = result.recovery
    give_up = result.give_up
    return StudyAidResultView(
        month=result.month,
        months=[_month_view(row) for row in result.months],
        aid_months=result.aid_months,
        counted_so_far=money(result.counted_so_far, "counted_so_far", calculated),
        estimate=None
        if result.estimate is None
        else money(result.estimate.value, "estimate", ProvenanceKind.ESTIMATED),
        # Without steps (a refused year) the projection is an estimate when a month is.
        projection=money(
            result.projection,
            "projection",
            ProvenanceKind.ESTIMATED if estimated else calculated,
        ),
        limit=None if result.limit is None else money(result.limit, "limit", calculated),
        tolerance=None
        if result.tolerance is None
        else money(result.tolerance, "limit", calculated),
        headroom=None
        if result.headroom is None
        else money(result.headroom, "headroom", calculated),
        excess=None if result.excess is None else money(result.excess, "excess", calculated),
        recovery=None
        if recovery is None
        else RecoveryView(
            months=list(recovery.months),
            aid=money(recovery.aid, "recovered_aid", calculated),
            surcharge=money(recovery.surcharge, "surcharge", calculated),
            total=money(recovery.total, "recovery_total", calculated),
        ),
        give_up=None
        if give_up is None
        else GiveUpView(
            months=[
                GiveUpMonthView(month=m.month, aid=m.aid, action=m.action) for m in give_up.months
            ],
            aid=give_up.aid,
            limit_after=money(give_up.limit_after, "limit_after", calculated),
        ),
        provenance=result.provenance,
        trace=StudyAidTraceView(
            year=result.trace.year,
            month=result.trace.month,
            rules_version=result.trace.rules_version,
            steps=[
                _step_view(step, result.trace.month, shown[step.code], {})
                for step in result.trace.steps
            ],
            assumptions=list(result.trace.assumptions),
            reason=result.trace.reason,
        ),
    )


async def _study_aid(
    ctx: ViewContext, year: int | None, override: study_aid.StudyAidOverride | None
) -> StudyAidView:
    year = year or ctx.today.year
    facts = await ctx.repo(FactRepository).list(status=FactStatus.CONFIRMED)
    case = CaseFile(facts=tuple(facts))
    if not is_student(case, ctx.today):
        return StudyAidView(
            today=ctx.today,
            year=year,
            applies=False,
            reason=StudyAidViewReason.NOT_A_STUDENT,
            return_by=fixed_due_date(STUDY_AID_RETURN, year),
            result=None,
        )
    served = await CorpusRepository(ctx.session).reviewed_parameter_periods()
    try:
        result = study_aid_result(case, served, ctx.today, year, override)
    except study_aid.StudyAidOverrideError:
        # `from None`: the engine's message names the months asked for.
        raise StudyAidRequestError(["given_up"], "not_an_aid_month") from None
    if override is not None and override.expected_earned is not None and result.estimate is None:
        # Every month from the clock's has its own income: the pay would change nothing.
        raise StudyAidRequestError(["expected_earned"], "no_estimated_month")
    return StudyAidView(
        today=ctx.today,
        year=year,
        applies=True,
        reason=None if result.reason is None else StudyAidViewReason(result.reason.value),
        return_by=fixed_due_date(STUDY_AID_RETURN, year),
        result=result_view(result),
    )


async def load_study_aid(ctx: ViewContext, year: int | None = None) -> StudyAidView:
    """The year (this year by default) at today's month."""
    return await _study_aid(ctx, year, None)


async def preview_study_aid(ctx: ViewContext, request: StudyAidPreviewRequest) -> StudyAidView:
    """The year as it would be with the expected pay and the months given up. Raises
    StudyAidRequestError for a month that has no aid or pay no month would use."""
    override = study_aid.StudyAidOverride(
        expected_earned=request.expected_earned, given_up=tuple(request.given_up)
    )
    return await _study_aid(ctx, request.year, override)
