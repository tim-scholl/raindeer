"""answer_onboarding: onboarding answers become facts (user; an agent proposes; ADR-0008).

A user's answer is a confirmed fact and replaces what was believed or proposed for its key.
An agent's answer is a proposed fact plus a finding whose follow-up command confirms it; an
answer still waiting in the inbox with the same value gets that fact and finding back.
"""

from collections.abc import Sequence
from typing import Annotated, Self
from uuid import UUID

from pydantic import Field, model_validator

from raindeer.commands._case import lock_case_file
from raindeer.commands._facts import (
    CONFIRM_FACT,
    fact_ref,
    new_user_fact,
    request_recomputation,
    supersede_open,
)
from raindeer.commands._framework import (
    AgentMode,
    CommandContext,
    CommandInput,
    command,
    open_proposals,
    record_proposal,
)
from raindeer.db.repositories import FactRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.fact_keys import FACT_KEYS, ProvenanceKind, fact_key, validate_fact_value
from raindeer.domain.models import Fact
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import FactStatus
from raindeer.domain.values import FactValue


class OnboardingAnswer(CommandInput):
    # A key from the fact key registry; the onboarding spec decides which ones are asked.
    key: str
    value: FactValue

    @model_validator(mode="after")
    def _value_fits_the_key(self) -> Self:
        validate_fact_value(self.key, self.value)
        if fact_key(self.key).periodic:
            # A monthly value needs its month, which an onboarding answer doesn't carry.
            raise ValueError(f"{self.key} can't be answered in onboarding")
        return self


class AnswerOnboarding(CommandInput):
    """One or more answers; questions left out keep their earlier answer."""

    answers: Annotated[tuple[OnboardingAnswer, ...], Field(max_length=len(FACT_KEYS))]

    @model_validator(mode="after")
    def _one_answer_per_key(self) -> Self:
        # Not `min_length=1` on the field: Pydantic counts only the valid items of a tuple, so
        # one bad answer would be reported a second time as "too short".
        if not self.answers:
            raise ValueError("at least one answer is required")
        keys = [answer.key for answer in self.answers]
        if len(set(keys)) != len(keys):
            raise ValueError("a key is answered more than once")
        return self


@command(
    "answer_onboarding",
    input=AnswerOnboarding,
    actors={ActorKind.USER, ActorKind.AGENT},
    agent_mode=AgentMode.PROPOSE,
    handles_proposals=True,
)
async def answer_onboarding(ctx: CommandContext, input: AnswerOnboarding) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    if ctx.proposing:
        return await _propose(ctx, input)
    facts = FactRepository(ctx.session, ctx.cipher)
    refs: list[ResultRef] = []
    for answer in input.answers:
        replaced, superseded = await supersede_open(ctx, answer.key, month=None, proposals=True)
        fact = new_user_fact(
            ctx, answer.key, answer.value, FactStatus.CONFIRMED, supersedes_id=replaced
        )
        await facts.add(fact)
        refs += [*superseded, fact_ref(fact)]
    request_recomputation(ctx)
    return refs


async def _propose(ctx: CommandContext, input: AnswerOnboarding) -> list[ResultRef]:
    """An agent's answers change nothing that is believed: one finding per proposed fact,
    because accepting a finding runs one follow-up command."""
    facts = FactRepository(ctx.session, ctx.cipher)
    waiting = await _waiting_answers(ctx)
    refs: list[ResultRef] = []
    for answer in input.answers:
        same = [f for f in waiting if (f.key, f.value) == (answer.key, answer.value)]
        if same:
            # Proposing it again returns the open finding (ADR-0008 amendment 2026-11-03).
            fact = same[0]
        else:
            fact = new_user_fact(ctx, answer.key, answer.value, FactStatus.PROPOSED)
            await facts.add(fact)
        proposal = await record_proposal(
            ctx,
            CONFIRM_FACT,
            {"fact_id": str(fact.id)},
            related=[ObjectRef(type=ObjectType.FACT, id=fact.id)],
        )
        refs += [fact_ref(fact), proposal]
    return refs


async def _waiting_answers(ctx: CommandContext) -> list[Fact]:
    """Agents' answers still in the inbox: the proposed facts of open `confirm_fact` proposals."""
    facts = FactRepository(ctx.session, ctx.cipher)
    waiting = []
    for _, proposal in await open_proposals(ctx, CONFIRM_FACT):
        fact_id = proposal.input.get("fact_id")
        fact = await facts.get(UUID(fact_id)) if isinstance(fact_id, str) else None
        # A document's proposed fact has its own review; only stated answers are compared.
        if (
            fact is not None
            and fact.status is FactStatus.PROPOSED
            and fact.source_type is ProvenanceKind.USER
            and fact.valid_from is None
            and fact.valid_to is None
        ):
            waiting.append(fact)
    return waiting
