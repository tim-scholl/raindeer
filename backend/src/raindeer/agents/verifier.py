"""The verifier: every claim an agent writes is checked before a user sees it (ADR-0024, task 7.11).

First the code checks (`agents/claims.py`): a claim that fails one never reaches the model. Then
the verify alias (prompt `verify_claim`), another model family than the writer's except on the
showcase mapping (ADR-0022 amendment 2026-11-14), judges each remaining claim alone against
what it cites: the passages of its section versions as public
text, the tool outputs that returned its objects as the model read them (redacted), or the
catalog text. The statement and each source are user messages of their own, typed for the egress
guard as they are, so the judge's layout needs no text of its own. A claim's slots go with
their values, so the judge can tell an amount used as the wrong value. Only `supported` claims
are kept; the others are counted as removed.

A judge whose answer fails validation twice removes its claim. A model that is unavailable or
refuses the request fails the whole verification: the caller decides what the answer becomes.
"""

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from functools import cache
from typing import Final, Self
from uuid import UUID

import structlog
from pydantic import BaseModel, ConfigDict, model_validator

from raindeer.agents.claims import (
    CheckedClaim,
    ClaimRefusal,
    ModelClaim,
    RunEvidence,
    SlotSources,
    check_claim,
)
from raindeer.agents.handles import Handles
from raindeer.agents.tools import ToolText, redacted
from raindeer.commands._framework import CommandServices
from raindeer.corpus.tools import passage_text
from raindeer.db.repositories import DeadlineRepository, DecisionRepository
from raindeer.domain.claims import (
    CatalogCitation,
    Claim,
    ObjectCitation,
    ResolvedSlot,
    SectionCitation,
    SlotUnit,
    TextRun,
    VerifiedText,
)
from raindeer.domain.models import Deadline, Decision
from raindeer.domain.refs import ObjectType
from raindeer.domain.values import DateValue, IntegerValue, MoneyValue, PeriodValue
from raindeer.llm.aliases import Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.errors import StructuredOutputError
from raindeer.llm.types import Message
from raindeer.prompts.registry import Prompt, load
from raindeer.queries._view import open_view
from raindeer.security.pii import RedactedText
from raindeer.security.public import PublicText

logger = structlog.get_logger(__name__)

VERIFY_PROMPT: Final = ("verify_claim", "v1")
# Judge calls in flight at once for one answer.
CONCURRENCY: Final = 4


class Verdict(StrEnum):
    SUPPORTED = "supported"
    PARTLY = "partly"
    UNSUPPORTED = "unsupported"


class VerdictReason(StrEnum):
    STATED = "stated"
    NOT_STATED = "not_stated"
    CONTRADICTED = "contradicted"
    OVERSTATED = "overstated"
    VALUE_MISMATCH = "value_mismatch"


class Judgement(BaseModel):
    """The judge's structured answer for one claim."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    verdict: Verdict
    reason: VerdictReason

    @model_validator(mode="after")
    def _stated_only_when_supported(self) -> Self:
        # An answer at odds with itself is invalid, so its claim is not kept on a guess.
        if (self.verdict is Verdict.SUPPORTED) != (self.reason is VerdictReason.STATED):
            raise ValueError("stated goes with supported, and only with it")
        return self


@dataclass(frozen=True)
class ClaimOutcome:
    """What became of one written claim: refused by a check, judged, or neither (the judge's
    answer was invalid twice)."""

    refusal: ClaimRefusal | None = None
    judgement: Judgement | None = None

    @property
    def kept(self) -> bool:
        return self.judgement is not None and self.judgement.verdict is Verdict.SUPPORTED


@dataclass(frozen=True)
class Verification:
    # The kept claims, with the removed count, as the answer stores them.
    text: VerifiedText
    # The kept claims with their resolved slots, in the same order.
    kept: tuple[CheckedClaim, ...]
    # One per written claim, in order (eval and tracing).
    outcomes: tuple[ClaimOutcome, ...]
    # The judge's alias, from its prompt: what the stored citations name as their verifier.
    alias: Alias


@cache
def verify_prompt() -> Prompt:
    return load(*VERIFY_PROMPT)


async def load_slot_sources(
    services: CommandServices, user_id: UUID, evidence: RunEvidence, subject: UUID | None = None
) -> SlotSources:
    """The stored decisions and deadlines the run returned, read in one short transaction."""
    decisions: dict[UUID, Decision] = {}
    deadlines: dict[UUID, Deadline] = {}
    async with open_view(services, user_id) as view:
        for ref in evidence.objects:
            if ref.type is ObjectType.DECISION:
                found_decision = await view.repo(DecisionRepository).get(ref.id)
                if found_decision is not None:
                    decisions[ref.id] = found_decision
            elif ref.type is ObjectType.DEADLINE:
                found_deadline = await view.repo(DeadlineRepository).get(ref.id)
                if found_deadline is not None:
                    deadlines[ref.id] = found_deadline
    return SlotSources(decisions=decisions, deadlines=deadlines, subject=subject)


async def verify_claims(
    llm: LlmClient,
    written: Sequence[ModelClaim],
    evidence: RunEvidence,
    handles: Handles,
    sources: SlotSources,
    *,
    catalog: Mapping[str, PublicText] | None = None,
    correlation_id: str | None = None,
) -> Verification:
    """Check every claim, judge those that pass, and keep the supported ones. `catalog` holds
    the entries a catalog claim may cite, with the text the judge reads for each.

    Raises ModelUnavailableError, ModelRequestError or EgressRefusedError from a judge call."""
    entries = catalog or {}
    checked = [check_claim(c, evidence, handles, sources, catalog=entries) for c in written]
    gate = asyncio.Semaphore(CONCURRENCY)

    async def judged(claim: CheckedClaim) -> Judgement | None:
        async with gate:
            return await judge(llm, claim, evidence, catalog=entries, correlation_id=correlation_id)

    try:
        async with asyncio.TaskGroup() as group:
            tasks = {
                index: group.create_task(judged(claim))
                for index, claim in enumerate(checked)
                if isinstance(claim, CheckedClaim)
            }
    except ExceptionGroup as failed:
        # The first model error, as one call would raise it; the group cancelled the others. A
        # second one at the same time (an egress refusal next to an outage) is not raised.
        raise failed.exceptions[0] from None
    outcomes: list[ClaimOutcome] = []
    kept: list[CheckedClaim] = []
    for index, claim in enumerate(checked):
        if not isinstance(claim, CheckedClaim):
            outcomes.append(ClaimOutcome(refusal=claim))
            continue
        outcome = ClaimOutcome(judgement=tasks[index].result())
        outcomes.append(outcome)
        if outcome.kept:
            kept.append(claim)
    text = VerifiedText(
        claims=tuple(c.claim for c in kept), removed_claims=len(written) - len(kept)
    )
    return Verification(
        text=text, kept=tuple(kept), outcomes=tuple(outcomes), alias=verify_prompt().alias
    )


async def judge(
    llm: LlmClient,
    claim: CheckedClaim,
    evidence: RunEvidence,
    *,
    catalog: Mapping[str, PublicText] | None = None,
    correlation_id: str | None = None,
) -> Judgement | None:
    """The judge's verdict on one checked claim; None when its answer was invalid twice."""
    prompt = verify_prompt()
    # The instruction, then the statement, then one message per source (the prompt says so).
    messages = [*prompt.render(), Message("user", await _statement(claim))]
    messages += [Message("user", source) for source in _sources(claim, evidence, catalog or {})]
    try:
        result = await llm.structured(
            prompt.alias,
            messages,
            Judgement,
            prompt.context(correlation_id),
            temperature=prompt.temperature,
        )
    except StructuredOutputError:
        logger.warning("verifier.invalid_answer", correlation_id=correlation_id)
        return None
    return result.output


async def _statement(claim: CheckedClaim) -> RedactedText:
    """The claim's text with each slot as its value and name, redacted: the text runs are model
    output, and the values the user's."""
    return await redacted(claim_text(claim.claim, claim.slots))


def claim_text(claim: Claim, slots: Sequence[ResolvedSlot]) -> str:
    """A claim's text with each slot as its value and name, not redacted: `412.00 EUR
    [decision.amount]` (also how the chat agent sends an earlier answer back, task 7.13)."""
    values = iter(slots)
    return "".join(
        part.text if isinstance(part, TextRun) else _value(next(values)) for part in claim.parts
    )


def _sources(
    claim: CheckedClaim, evidence: RunEvidence, catalog: Mapping[str, PublicText]
) -> list[ToolText]:
    """What each citation points at, in order: the code checks made sure each is there."""
    sources: list[ToolText] = []
    for citation in claim.claim.citations:
        match citation:
            case SectionCitation():
                found = evidence.passages[citation.section_version_id]
                sources.append(passage_text(found, evidence.language))
            case ObjectCitation():
                sources.extend(evidence.objects[citation.object])
            case CatalogCitation():
                sources.append(catalog[citation.entry])
    return sources


def _value(slot: ResolvedSlot) -> str:
    """A slot's value in a neutral form, with its name: `412.00 EUR [decision.amount]`."""
    value = slot.value
    match value:
        case MoneyValue():
            cents = value.value.cents
            sign = "-" if cents < 0 else ""
            text = f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02d} EUR"
        case DateValue():
            text = _date(value.value)
        case PeriodValue():
            period = value.value
            start = _date(period.start)
            text = f"from {start}" if period.end is None else f"{start} to {_date(period.end)}"
        case IntegerValue():
            text = str(value.value)
        case _:
            text = str(value.value)
    if slot.unit is SlotUnit.EUR_PER_MONTH:
        text += " per month"
    elif slot.unit is SlotUnit.DAYS:
        text += " days"
    return f"{text} [{slot.slot}]"


def _date(day: date) -> str:
    return day.isoformat()
