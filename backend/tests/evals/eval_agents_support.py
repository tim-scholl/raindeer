"""Checks the agent eval's questions and claims share (task 7.8): sections against the recorded
Finlex fixtures, and golden objects against the personas and their golden documents.

A golden object is a Kela letter's decision row or its deadline, or a document, of one persona.
What a slot names must be on the object: a decision field the golden extraction holds, or the
letter's deadline, which the seed proposes only while it is still open on the review day. The
deadline engine decides that, on the letter's values as the review confirms them.
"""

import gzip
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import cache
from typing import Any

from raindeer.corpus.akn import parse_statute
from raindeer.corpus.history import HistoricalWording, StatuteHistory, build_history
from raindeer.domain.corpus import Language
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import (
    AppealType,
    Authority,
    BenefitCode,
    DeliveryMethod,
    DocumentType,
)
from raindeer.domain.models import AppealInstructions, Decision
from raindeer.domain.statuses import DecisionStatus
from raindeer.engines.deadlines.appeal import AppealDeadline, appeal_deadline
from raindeer.evals.agents.refs import GoldenObject, GoldenObjectType, SectionCite
from raindeer.evals.corpus_fixtures import fixture_path, read_manifest
from raindeer.evals.documents.golden import GoldenDocument, load_golden
from raindeer.evals.documents.paths import GOLDEN_DIR
from raindeer.evals.seed import Persona, load_persona

GOLDEN = load_golden(GOLDEN_DIR)
# The decision fields each slot reads, on the letter (`letter`) or its period row (`row`).
DECISION_SLOTS = {
    "decision.amount": ("row", "amount"),
    "decision.period": ("row", "period"),
    "decision.income_basis_monthly": ("row", "income_basis_monthly"),
    "decision.decision_date": ("letter", "decision_date"),
    "decision.sent_date": ("letter", "sent_date"),
    "decision.appeal.period_days": ("letter", "appeal"),
}
DEADLINE_SLOT = "deadline.due_date"


@cache
def persona(name: str) -> Persona:
    return load_persona(name)


@cache
def history(statute_id: str, language: Language) -> StatuteHistory:
    versions = read_manifest()["statutes"][statute_id][language]["versions"]
    return build_history(
        parse_statute(
            gzip.decompress(fixture_path(statute_id, language, entry["version"]).read_bytes())
        )
        for entry in versions
    )


def normalised(text: str) -> str:
    return " ".join(text.split())


def check_section(cite: SectionCite, language: Language, day: date) -> None:
    """The section is in force and not repealed on `day`, and its quote is among its words."""
    found = history(cite.statute, language).in_force(cite.section, day)
    label = f"{cite.statute} § {cite.section} ({language})"
    assert isinstance(found, HistoricalWording), f"{label} is not covered on {day}"
    assert not found.repealed, f"{label} is repealed on {day}"
    text = normalised(" ".join([found.heading or "", *found.subsections]))
    assert normalised(cite.quote) in text, f"quote not in {label} on {day}: {cite.quote!r}"


@dataclass(frozen=True)
class Resolved:
    """A golden object with what the eval needs of it."""

    document: GoldenDocument
    # The decision row's period, amounts and income basis; None for a document.
    row: dict[str, Any] | None
    # The date its claims are made as of: ADR-0024's for a letter, else the persona's seed day.
    as_of: date
    deadline_open: bool

    def has_slot(self, slot: str) -> bool:
        if slot == DEADLINE_SLOT:
            return self.deadline_open
        if self.row is None:
            return False
        where, field = DECISION_SLOTS[slot]
        assert self.document.extraction is not None
        value = (self.row if where == "row" else self.document.extraction).get(field)
        return value is not None


def resolve(persona_name: str, ref: GoldenObject) -> Resolved:
    owner = persona(persona_name)
    assert ref.document in owner.documents, f"{ref.document} isn't one of {persona_name}'s"
    document = GOLDEN[ref.document]
    if ref.type is GoldenObjectType.DOCUMENT:
        return Resolved(document, None, owner.seeded_on, deadline_open=False)
    assert document.type is DocumentType.KELA_DECISION, f"{ref.document} isn't a Kela letter"
    assert document.extraction is not None
    rows = document.extraction["periods"]
    if ref.period_start is None:
        assert len(rows) == 1, f"{ref.document} has {len(rows)} periods: name one by its start"
        (row,) = rows
    else:
        matching = [r for r in rows if r["period"]["start"] == ref.period_start.isoformat()]
        assert matching, f"{ref.document} has no period starting {ref.period_start}"
        (row,) = matching
    open_ = _deadline_open(document, owner.seeded_on)
    if ref.type is GoldenObjectType.DEADLINE:
        assert open_, f"{ref.document} has no open deadline on {owner.seeded_on}"
    return Resolved(document, row, _letter_as_of(document, row), open_)


def _letter_as_of(document: GoldenDocument, row: dict[str, Any]) -> date:
    """ADR-0024: the start of the decision's period, or its decision date without one."""
    if row["period"] is not None:
        return date.fromisoformat(row["period"]["start"])
    assert document.extraction is not None
    return date.fromisoformat(document.extraction["decision_date"])


def _deadline_open(document: GoldenDocument, seeded_on: date) -> bool:
    """Whether the engine gives the letter a deadline on the seed's review day; a past-due one
    isn't proposed."""
    extraction = document.extraction
    assert extraction is not None
    appeal = extraction["appeal"]
    at = datetime.combine(seeded_on, datetime.min.time(), UTC)
    decision = Decision(
        id=new_id(),
        user_id=new_id(),
        origin_event_id=new_id(),
        created_at=at,
        updated_at=at,
        document_id=new_id(),
        authority=Authority(extraction["authority"]),
        benefit=BenefitCode(extraction["benefit"]),
        decision_date=_date(extraction["decision_date"]),
        sent_date=_date(extraction["sent_date"]),
        delivery_method=_method(extraction["delivery_method"]),
        appeal=None
        if appeal is None
        else AppealInstructions(
            type=AppealType(appeal["type"]),
            recipient=appeal["recipient"],
            period_days=appeal["period_days"],
        ),
        status=DecisionStatus.ACTIVE,
    )
    return isinstance(appeal_deadline(decision, seeded_on), AppealDeadline)


def _date(value: str | None) -> date | None:
    return None if value is None else date.fromisoformat(value)


def _method(value: str | None) -> DeliveryMethod | None:
    return None if value is None else DeliveryMethod(value)
