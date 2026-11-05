"""Golden objects to seeded rows (task 7.8b): the agent eval's questions and claims name an
object by persona, golden document and period start, since seeded ids are new on every seed."""

from uuid import UUID

from raindeer.commands._framework import CommandServices
from raindeer.db.repositories import DecisionRepository, DocumentRepository
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.evals.agents.refs import GoldenObject, GoldenObjectType
from raindeer.evals.seed import Persona
from raindeer.queries._view import open_view
from raindeer.queries.timeline import load_timeline


class GoldenObjectError(LookupError):
    """A golden object names no seeded row, or more than one."""


async def seeded_ref(
    services: CommandServices, user_id: UUID, persona: Persona, golden: GoldenObject
) -> ObjectRef:
    """The seeded object `golden` names. Documents are seeded in the persona's order, so the
    n-th stored document (ids sort by time) is the persona's n-th."""
    if golden.document not in persona.documents:
        raise GoldenObjectError(f"{persona.persona} has no document {golden.document}")
    async with open_view(services, user_id) as view:
        documents = sorted(await view.repo(DocumentRepository).list(), key=lambda d: d.id)
        decisions = await view.repo(DecisionRepository).list()
        timeline = await load_timeline(view)
    document_id = documents[persona.documents.index(golden.document)].id
    if golden.type is GoldenObjectType.DOCUMENT:
        return ObjectRef(type=ObjectType.DOCUMENT, id=document_id)
    rows = [
        d
        for d in decisions
        if d.document_id == document_id
        and (golden.period_start is None or (d.period and d.period.start == golden.period_start))
    ]
    decision_id = _one(rows, golden, "decision").id
    if golden.type is GoldenObjectType.DECISION:
        return ObjectRef(type=ObjectType.DECISION, id=decision_id)
    deadlines = [
        e for e in timeline.entries if e.kind == "deadline" and e.source_decision_id == decision_id
    ]
    return ObjectRef(type=ObjectType.DEADLINE, id=_one(deadlines, golden, "deadline").id)


def _one[T](found: list[T], golden: GoldenObject, what: str) -> T:
    if len(found) != 1:
        period = f" from {golden.period_start}" if golden.period_start else ""
        raise GoldenObjectError(
            f"{golden.document}{period}: {len(found)} seeded {what} rows, not one"
        )
    return found[0]
