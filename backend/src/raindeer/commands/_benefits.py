"""What `recompute_benefits` and the commands that ask for it share (ADR-0028 "Recomputation").

The fact commands, `review_document`, `record_extraction` and `answer_onboarding` queue the job
after they commit (`request_recomputation` in `_facts`); the worker job runs
`recompute_benefits` as the system. Here: the job's names, reading the case file as the rules
see it, and writing the benefit rows.
"""

from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from raindeer.commands._case import touched_at
from raindeer.commands._framework import CommandContext
from raindeer.db.repositories import (
    BenefitRepository,
    DecisionRepository,
    DocumentRepository,
    ExtractionRepository,
    FactRepository,
)
from raindeer.domain.corpus import ServedParameter
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import BenefitCode, DocumentType
from raindeer.domain.models import Benefit, Document
from raindeer.domain.refs import ObjectType, ResultRef
from raindeer.domain.statuses import DocumentStatus, FactStatus
from raindeer.domain.values import CodeValue
from raindeer.engines.deadlines.rules import STUDY_AID_RETURN, fixed_due_date
from raindeer.engines.rules import study_aid
from raindeer.engines.rules.assess import Assessment, StoredAssessment
from raindeer.engines.rules.case_inputs import CaseFile, valid_fact, withholding_rate
from raindeer.engines.rules.inputs import InputValue
from raindeer.security.crypto import FieldCipher

RECOMPUTE_TASK = "raindeer.worker.recompute_benefits"
# The system actor's name on the job's events.
RECOMPUTE_JOB = "benefits"


def benefit_ref(benefit: Benefit) -> ResultRef:
    return ResultRef(type=ObjectType.BENEFIT, id=benefit.id, status=benefit.status.value)


async def load_case_file(ctx: CommandContext) -> CaseFile:
    """The confirmed facts, every decision (a revision's superseded rows tell a change) and the
    withholding rate of the latest reviewed payslip (D11)."""
    return await read_case_file(ctx.session, ctx.cipher)


async def read_case_file(session: AsyncSession, cipher: FieldCipher) -> CaseFile:
    """`load_case_file` for a read without a command: the scenario preview (task 6.11)."""
    facts = await FactRepository(session, cipher).list(status=FactStatus.CONFIRMED)
    decisions = await DecisionRepository(session, cipher).list()
    return CaseFile(
        facts=tuple(facts),
        decisions=tuple(decisions),
        withholding_rate=await _withholding_rate(session, cipher),
    )


async def _withholding_rate(
    session: AsyncSession, cipher: FieldCipher
) -> InputValue[Decimal] | None:
    """The latest received reviewed payslip's rate; None without one or when it can't be read."""
    documents = await DocumentRepository(session, cipher).list(status=DocumentStatus.REVIEWED)
    payslips = [d for d in documents if d.type is DocumentType.PAYSLIP]
    if not payslips:
        return None
    latest: Document = max(payslips, key=lambda d: (d.received_at, d.id))
    extraction = await ExtractionRepository(session, cipher).latest_for_document(latest.id)
    return None if extraction is None else withholding_rate(extraction)


def stored(assessment: Assessment, code: BenefitCode) -> StoredAssessment:
    return StoredAssessment(
        assessment=assessment.benefit(code),
        reproductions=tuple(r for r in assessment.reproductions if r.benefit is code),
    )


async def write_benefits(ctx: CommandContext, assessment: Assessment) -> list[ResultRef]:
    """One row per benefit: added, updated where anything differs, else left alone (a rerun
    on an unchanged case file writes nothing)."""
    repository = BenefitRepository(ctx.session, ctx.cipher)
    existing: dict[BenefitCode, Benefit] = {}
    for row in await repository.list():
        # Should a second row exist, the earliest one is kept up to date.
        existing.setdefault(row.benefit_code, row)
    refs: list[ResultRef] = []
    for item in assessment.benefits:
        values: dict[str, object] = {
            "status": item.status,
            "amount_monthly": item.amount,
            "period": item.period,
            "basis": item.basis,
            "rules_version": assessment.rules_version,
            "trace": stored(assessment, item.benefit).model_dump(mode="json"),
        }
        current = existing.get(item.benefit)
        if current is None:
            added = _new_benefit(ctx, item.benefit, values)
            await repository.add(added)
            refs.append(benefit_ref(added))
            continue
        if all(getattr(current, field) == value for field, value in values.items()):
            continue
        changed = current.evolve(**values, updated_at=touched_at(ctx, current))
        await repository.update(changed)
        refs.append(benefit_ref(changed))
    return refs


def _new_benefit(ctx: CommandContext, code: BenefitCode, values: dict[str, object]) -> Benefit:
    return Benefit.model_validate(
        {
            "id": new_id(),
            "user_id": ctx.user_id,
            "origin_event_id": ctx.event_id,
            "created_at": ctx.now,
            "updated_at": ctx.now,
            "benefit_code": code,
            **values,
        }
    )


def is_student(case: CaseFile, today: date) -> bool:
    """The confirmed main situation is `student`; the study aid's views and finding apply only
    then (ADR-0034, phase 12 D9)."""
    fact = valid_fact(case, "situation.main", today.replace(day=1))
    return fact is not None and fact.value == CodeValue(value="student")


def study_aid_years(today: date) -> tuple[int, ...]:
    """The calendar years the study aid concerns on `today`: this year, and last year until its
    return date (30 April) has passed, since last year's aid can still be returned."""
    last = today.year - 1
    if today <= fixed_due_date(STUDY_AID_RETURN, last):
        return (last, today.year)
    return (today.year,)


def study_aid_result(
    case: CaseFile,
    served: Iterable[ServedParameter],
    today: date,
    year: int,
    override: study_aid.StudyAidOverride | None = None,
) -> study_aid.StudyAidResult:
    """The year's income limit at `today`'s month over the case file's confirmed facts."""
    return study_aid.compute(year, today.replace(day=1), case.facts, served, override=override)


def recompute_lock(user_id: UUID) -> str:
    """One waiting job per user is enough: each run reads everything committed by then."""
    return f"{RECOMPUTE_TASK}:{user_id}"
