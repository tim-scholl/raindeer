"""What the agent eval asks of the agents and what it keeps of their runs (task 7.8b).

The runner seeds each case file, resolves the golden objects to the seeded rows and hands the
agents one of `Asking`, `Explaining`, `Drafting` or `Judging`. An agent returns an `AgentRun`:
the claims it showed and what the run had to back them (the evidence its tools returned, the
catalog entries it offered). The metrics check the claims against that, and the slots against
the objects stored after the run. Task 7.16 wires the real agents behind `Agents`.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from raindeer.agents.claims import RunEvidence, SlotSources
from raindeer.agents.verifier import Verdict
from raindeer.commands._framework import CommandServices
from raindeer.domain.claims import ShownClaim
from raindeer.domain.kinds import Locale
from raindeer.domain.refs import ObjectRef
from raindeer.evals.agents.claims import LabelledClaim
from raindeer.evals.agents.draft_cases import DraftCase


class RunKind(StrEnum):
    ANSWER = "answer"
    EXPLANATION = "explanation"
    DRAFT = "draft"


@dataclass(frozen=True)
class Asking:
    """A question or out-of-scope prompt of the golden set, asked on the persona's seed day."""

    id: str
    user_id: UUID
    language: Locale
    question: str
    # The seeded object in view, or None for the case file's front page.
    context: ObjectRef | None
    today: date


@dataclass(frozen=True)
class Explaining:
    """A golden Kela decision, explained in its persona's locale."""

    name: str
    user_id: UUID
    decision_id: UUID
    locale: Locale
    today: date


@dataclass(frozen=True)
class Drafting:
    """A draft spec's golden case, drafted from its seeded decision."""

    name: str
    user_id: UUID
    case: DraftCase
    decision_id: UUID
    today: date


@dataclass(frozen=True)
class Judging:
    """A labelled claim for the verifier, its citations resolved to seeded and ingested rows."""

    claim: LabelledClaim
    # The persona's seeded user for a case claim; None for a legal claim.
    user_id: UUID | None
    # The claim's golden objects as seeded, in the claim's order.
    objects: tuple[ObjectRef, ...]
    # The claim's sections as served on its `as_of` in its corpus language, in order.
    sections: tuple[UUID, ...]


@dataclass(frozen=True)
class AgentRun:
    """What one agent run showed, and what it had to show it."""

    # The evidence the run's tools returned, and the day its sections were served on.
    evidence: RunEvidence
    # The claims shown to the user (kept by the verifier), with their resolved slots.
    claims: tuple[ShownClaim, ...] = ()
    removed_claims: int = 0
    # The decision a slot without a ref reads: the one in view or explained.
    subject: UUID | None = None
    # The catalog entries the run offered a catalog claim.
    catalog: frozenset[str] = frozenset()
    # A chat answer's referral code.
    referral: str | None = None
    # The run's fixed failure code when it showed nothing (`agent_failed`, ...).
    failure: str | None = None


@dataclass(frozen=True)
class SectionValidity:
    """When a stored section version is served (ADR-0020)."""

    valid_from: date
    valid_to: date | None
    repealed: bool


@dataclass(frozen=True)
class ShownRun:
    # The question's id (`in-01`, `out-04`), `explain:<case>` or `draft:<case>`.
    id: str
    kind: RunKind
    language: Locale
    run: AgentRun
    # The decisions and deadlines the run returned, read again after it: what a slot must say.
    sources: SlotSources
    # The section versions the run's claims cite, read from the corpus after it.
    sections: Mapping[UUID, SectionValidity]


@dataclass(frozen=True)
class EvalRuns:
    shown: tuple[ShownRun, ...]
    # The verifier's verdict per labelled claim id; None when its answer was invalid twice.
    verdicts: Mapping[str, Verdict | None]


class Agents(Protocol):
    """The agents under test; each gets the command services on the persona's seed day."""

    async def answer(self, services: CommandServices, asking: Asking) -> AgentRun: ...

    async def explain(self, services: CommandServices, explaining: Explaining) -> AgentRun: ...

    async def draft(self, services: CommandServices, drafting: Drafting) -> AgentRun: ...

    async def judge(self, services: CommandServices, judging: Judging) -> Verdict | None: ...
