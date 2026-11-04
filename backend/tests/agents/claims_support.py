"""Builders for the claims and verifier tests (task 7.11): stored objects, passages, and a run's
evidence and handles as the runtime builds them from its tools' outputs."""

from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from raindeer.agents.claims import (
    CheckedClaim,
    ClaimRefusal,
    ModelClaim,
    RunEvidence,
    SlotSources,
    check_claim,
)
from raindeer.agents.handles import Handles
from raindeer.agents.tools import ToolOutput, ToolText
from raindeer.corpus.tools import Passage
from raindeer.domain.corpus import Language
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import AppealType, Authority, BenefitCode, DeadlineKind
from raindeer.domain.models import AppealInstructions, Deadline, Decision
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import DeadlineStatus, DecisionStatus
from raindeer.domain.values import DatePeriod, Money
from raindeer.security.pii import RedactedText, redact

AS_OF = date(2026, 9, 1)
NOW = datetime(2026, 9, 10, 9, 0, tzinfo=UTC)
CATALOG = frozenset({"referral.legal_aid"})


def decision(**changes: Any) -> Decision:
    fields: dict[str, Any] = {
        "id": new_id(),
        "user_id": new_id(),
        "origin_event_id": new_id(),
        "created_at": NOW,
        "updated_at": NOW,
        "document_id": new_id(),
        "authority": Authority.KELA,
        "benefit": BenefitCode.HOUSING_ALLOWANCE,
        "decision_date": date(2026, 8, 28),
        "sent_date": date(2026, 8, 29),
        "period": DatePeriod(start=date(2026, 9, 1), end=date(2027, 8, 31)),
        "amount": Money(cents=41_200),
        "legal_basis": ("Laki yleisestä asumistuesta 938/2014",),
        "appeal": AppealInstructions(type=AppealType.APPEAL, recipient="Kela", period_days=30),
        "income_basis_monthly": Money(cents=98_000),
        "status": DecisionStatus.ACTIVE,
    }
    return Decision(**(fields | changes))


def deadline(source: Decision, **changes: Any) -> Deadline:
    fields: dict[str, Any] = {
        "id": new_id(),
        "user_id": source.user_id,
        "origin_event_id": new_id(),
        "created_at": NOW,
        "updated_at": NOW,
        "kind": DeadlineKind.APPEAL,
        "due_date": date(2026, 10, 5),
        "rule_id": "appeal_window",
        "rule_inputs": {},
        "source_decision_id": source.id,
        "status": DeadlineStatus.PROPOSED,
    }
    return Deadline(**(fields | changes))


def passage(**changes: Any) -> Passage:
    fields: dict[str, Any] = {
        "section_version_id": new_id(),
        "statute_id": "938/2014",
        "section_key": "34",
        "label": "34 §",
        "heading": "Muutoksenhaku",
        "subsections": ("TEST saa hakea muutosta kirjallisella valituksella.",),
        "valid_from": date(2015, 1, 1),
        "valid_to": None,
        "repealed": False,
    }
    return Passage(**(fields | changes))


class Run:
    """One run's evidence and handles, as the runtime builds them from its tools' outputs."""

    def __init__(self) -> None:
        self.handles = Handles()
        self.evidence = RunEvidence(as_of=AS_OF, language=Language.FIN)
        self.decisions: dict[UUID, Decision] = {}
        self.deadlines: dict[UUID, Deadline] = {}
        self.subject: UUID | None = None

    def retrieve(self, found: Passage) -> str:
        self.evidence.add(ToolOutput(text=_text("{}"), passages=(found,)))
        return self.handles.handle(found.section_version_id)

    def returned(self, obj: Decision | Deadline, output: ToolText | None = None) -> str:
        """`obj` as a tool returned it, in `output` (an empty JSON object by default)."""
        kind = ObjectType.DECISION if isinstance(obj, Decision) else ObjectType.DEADLINE
        ref = ObjectRef(type=kind, id=obj.id)
        self.evidence.add(ToolOutput(text=output or _text("{}"), objects=(ref,)))
        if isinstance(obj, Decision):
            self.decisions[obj.id] = obj
        else:
            self.deadlines[obj.id] = obj
        return self.handles.handle(obj.id)

    @property
    def sources(self) -> SlotSources:
        return SlotSources(decisions=self.decisions, deadlines=self.deadlines, subject=self.subject)

    def check(self, data: dict[str, Any]) -> CheckedClaim | ClaimRefusal:
        claim = ModelClaim.model_validate(data)
        return check_claim(claim, self.evidence, self.handles, self.sources, catalog=CATALOG)


def _text(value: str) -> RedactedText:
    return redact(value)


def text(value: str) -> dict[str, Any]:
    return {"type": "text", "text": value}


def slot(name: str, ref: str | None = None) -> dict[str, Any]:
    return {"type": "slot", "slot": name, "ref": ref}


def checked(result: CheckedClaim | ClaimRefusal) -> CheckedClaim:
    assert isinstance(result, CheckedClaim), result
    return result
