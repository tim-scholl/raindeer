"""request_explanation and record_explanation (ADR-0024, task 7.12): one preparing or ready
explanation per decision, locale and prompt version; the explainer job queued after commit; the
outcome stored once, with its section citations as `verified`."""

from datetime import date
from typing import Any
from uuid import UUID

import pytest
from command_support import FixedClock, read_events, register, seed_decision, user_key

from corpus_support import seed_section_version
from raindeer.commands._explanations import (
    EXPLAIN_JOB,
    EXPLAIN_TASK,
    PROMPT_VERSION,
    explanation_lock,
)
from raindeer.commands._framework import (
    Actor,
    ActorNotPermittedError,
    CommandResult,
    CommandServices,
    InMemoryJobQueue,
    InvalidInputError,
    ObjectNotFoundError,
    TransitionNotAllowedError,
    dispatch,
)
from raindeer.commands.request_explanation import REQUEUE_AFTER
from raindeer.db.repositories import CitationRepository, ExplanationRepository
from raindeer.domain.claims import (
    Claim,
    ClaimKind,
    ObjectCitation,
    ResolvedSlot,
    SectionCitation,
    ShownClaim,
    TextRun,
    ValueSlot,
)
from raindeer.domain.explanations import ExplainedMode, ExplanationContent
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.ids import new_id
from raindeer.domain.models import Decision, Explanation
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import (
    CitationStatus,
    DecisionStatus,
    ExplanationFailure,
    ExplanationStatus,
)
from raindeer.domain.values import DatePeriod, Money, MoneyValue
from raindeer.llm.aliases import Alias
from raindeer.security.crypto import FieldCipher

SYSTEM = Actor.system(EXPLAIN_JOB)


async def _run(
    services: CommandServices,
    command: str,
    user_id: UUID,
    input: dict[str, Any],
    *,
    actor: Actor | None = None,
) -> CommandResult:
    return await dispatch(
        services,
        command,
        input,
        actor=actor or Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )


async def _request(
    services: CommandServices, user_id: UUID, decision_id: UUID, locale: str = "fi"
) -> UUID:
    result = await _run(
        services,
        "request_explanation",
        user_id,
        {"decision_id": str(decision_id), "locale": locale},
    )
    (ref,) = result.objects
    assert ref.type is ObjectType.EXPLANATION
    return ref.id


async def _explanations(services: CommandServices, user_id: UUID) -> list[Explanation]:
    async with services.session_factory() as session:
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        return await ExplanationRepository(session, cipher).list()


def _jobs(services: CommandServices) -> list[tuple[str, dict[str, str], str | None]]:
    assert isinstance(services.jobs, InMemoryJobQueue)
    return [(job.task, dict(job.args), job.lock) for job in services.jobs.jobs]


def _job(explanation_id: UUID, user_id: UUID) -> tuple[str, dict[str, str], str]:
    args = {"explanation_id": str(explanation_id), "user_id": str(user_id)}
    return (EXPLAIN_TASK, args, explanation_lock(explanation_id))


# --- request_explanation ------------------------------------------------------------------------


async def test_a_request_creates_a_preparing_explanation_and_queues_the_job(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    period = DatePeriod(start=date(2026, 9, 1), end=date(2027, 4, 30))
    decision = await seed_decision(services, user_id, period=period)

    explanation_id = await _request(services, user_id, decision.id, "sv")

    (stored,) = await _explanations(services, user_id)
    assert stored.id == explanation_id
    assert stored.status is ExplanationStatus.PREPARING
    assert (stored.decision_id, stored.locale.value) == (decision.id, "sv")
    assert stored.prompt_version == PROMPT_VERSION == "explain_decision/v1"
    # Cited as of the start of the decision's period (ADR-0024).
    assert stored.as_of == date(2026, 9, 1)
    assert stored.content is None
    assert _jobs(services) == [_job(explanation_id, user_id)]


async def test_without_a_period_it_is_cited_as_of_the_decision_date(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    decision = await seed_decision(services, user_id, decision_date=date(2026, 5, 8))

    await _request(services, user_id, decision.id)

    (stored,) = await _explanations(services, user_id)
    assert stored.as_of == date(2026, 5, 8)


async def test_a_second_request_reuses_the_preparing_one(services: CommandServices) -> None:
    # Its job may be running: queuing another would pay for the models twice.
    user_id = await register(services)
    decision = await seed_decision(services, user_id)

    first = await _request(services, user_id, decision.id)
    second = await _request(services, user_id, decision.id)

    assert second == first
    assert len(await _explanations(services, user_id)) == 1
    assert _jobs(services) == [_job(first, user_id)]


async def test_a_stale_preparing_explanation_has_its_job_queued_again(
    services: CommandServices,
) -> None:
    # A job lost with its worker runs after all; while one waits, the queue ignores the second.
    user_id = await register(services)
    decision = await seed_decision(services, user_id)
    first = await _request(services, user_id, decision.id)
    clock = services.clock
    assert isinstance(clock, FixedClock)
    clock.value += REQUEUE_AFTER

    second = await _request(services, user_id, decision.id)

    assert second == first
    assert _jobs(services) == [_job(first, user_id), _job(first, user_id)]


async def test_a_request_reuses_a_ready_explanation_without_a_job(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    decision = await seed_decision(services, user_id)
    explanation_id = await _request(services, user_id, decision.id)
    await _record(services, user_id, explanation_id, content=_content(decision))
    queued = len(_jobs(services))

    again = await _request(services, user_id, decision.id)

    assert again == explanation_id
    assert len(_jobs(services)) == queued


async def test_a_request_after_a_failed_one_starts_a_new_explanation(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    decision = await seed_decision(services, user_id)
    failed = await _request(services, user_id, decision.id)
    await _record(services, user_id, failed, failure=ExplanationFailure.HEADLINE_REMOVED)

    again = await _request(services, user_id, decision.id)

    assert again != failed
    stored = {e.id: e.status for e in await _explanations(services, user_id)}
    assert stored == {failed: ExplanationStatus.FAILED, again: ExplanationStatus.PREPARING}
    assert _jobs(services)[-1] == _job(again, user_id)


async def test_each_locale_has_its_own_explanation(services: CommandServices) -> None:
    user_id = await register(services)
    decision = await seed_decision(services, user_id)

    finnish = await _request(services, user_id, decision.id, "fi")
    english = await _request(services, user_id, decision.id, "en")

    assert finnish != english


@pytest.mark.parametrize("status", [DecisionStatus.PROPOSED, DecisionStatus.DISMISSED])
async def test_a_decision_not_in_force_is_refused(
    services: CommandServices, status: DecisionStatus
) -> None:
    user_id = await register(services)
    decision = await seed_decision(services, user_id, status=status)

    with pytest.raises(InvalidInputError) as refused:
        await _request(services, user_id, decision.id)

    assert refused.value.errors == [{"loc": ["decision_id"], "type": "not_in_force"}]
    assert await _explanations(services, user_id) == []
    assert _jobs(services) == []


async def test_a_superseded_decision_can_still_be_explained(services: CommandServices) -> None:
    user_id = await register(services)
    decision = await seed_decision(services, user_id, status=DecisionStatus.SUPERSEDED)

    await _request(services, user_id, decision.id)

    assert len(await _explanations(services, user_id)) == 1


async def test_another_users_decision_is_not_found(services: CommandServices) -> None:
    owner = await register(services)
    decision = await seed_decision(services, owner)
    other = await register(services)

    with pytest.raises(ObjectNotFoundError):
        await _request(services, other, decision.id)


# --- record_explanation -------------------------------------------------------------------------


def _content(decision: Decision, section_version_id: UUID | None = None) -> ExplanationContent:
    """A headline that names the decision's amount, and a legal claim when a section is given."""
    headline = ShownClaim(
        claim=Claim(
            kind=ClaimKind.CASE,
            parts=(
                TextRun(text="TEST Kela granted "),
                ValueSlot(slot="decision.amount", ref=decision.id),
            ),
            citations=(ObjectCitation(object=ObjectRef(type=ObjectType.DECISION, id=decision.id)),),
        ),
        slots=(
            ResolvedSlot(
                slot="decision.amount",
                ref=decision.id,
                value=MoneyValue(value=Money(cents=41200)),
                provenance=ProvenanceKind.DOCUMENT,
            ),
        ),
    )
    legal = ()
    if section_version_id is not None:
        legal = (
            ShownClaim(
                claim=Claim(
                    kind=ClaimKind.LEGAL,
                    parts=(TextRun(text="TEST the act says so."),),
                    citations=(SectionCitation(section_version_id=section_version_id),),
                )
            ),
        )
    return ExplanationContent(
        headline=headline,
        plain_language=ExplainedMode(removed_claims=2),
        easy_language=ExplainedMode(),
        legal_detail=ExplainedMode(claims=legal, removed_claims=1),
        unresolved_legal_basis=("TEST Laki yleistuesta",),
    )


async def _record(
    services: CommandServices,
    user_id: UUID,
    explanation_id: UUID,
    *,
    content: ExplanationContent | None = None,
    failure: ExplanationFailure | None = None,
    alias: str | None = None,
    actor: Actor = SYSTEM,
) -> CommandResult:
    input: dict[str, Any] = {"explanation_id": str(explanation_id)}
    if content is not None:
        input["content"] = content.model_dump(mode="json")
        input["verifier_alias"] = alias or Alias.VERIFY.value
    if failure is not None:
        input["failure_reason"] = failure.value
    return await _run(services, "record_explanation", user_id, input, actor=actor)


async def test_a_ready_explanation_stores_its_content_and_verified_citations(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    decision = await seed_decision(services, user_id)
    async with services.session_factory() as session, session.begin():
        section = await seed_section_version(session, key="17")
    explanation_id = await _request(services, user_id, decision.id)

    result = await _record(
        services, user_id, explanation_id, content=_content(decision, section.id)
    )

    (stored,) = await _explanations(services, user_id)
    assert stored.status is ExplanationStatus.READY
    assert stored.removed_claims == 3
    assert stored.content is not None
    (legal,) = stored.content.legal_detail.claims
    (cited,) = legal.claim.citations
    assert isinstance(cited, SectionCitation) and cited.citation_id is not None
    async with services.session_factory() as session:
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        (citation,) = await CitationRepository(session, cipher).list()
    assert citation.id == cited.citation_id
    assert citation.owner == ObjectRef(type=ObjectType.EXPLANATION, id=explanation_id)
    assert citation.section_version_id == section.id
    assert citation.status is CitationStatus.VERIFIED
    assert citation.verifier_alias == Alias.VERIFY.value
    # The rest as recorded: slots, case citations and the unresolved legal basis.
    assert stored.content.headline == _content(decision).headline
    assert stored.content.unresolved_legal_basis == ("TEST Laki yleistuesta",)
    assert [(r.type, r.status) for r in result.objects] == [(ObjectType.EXPLANATION, "ready")]
    (*_, event) = await read_events(services, user_id)
    assert (event.command, event.actor_id) == ("record_explanation", EXPLAIN_JOB)


async def test_a_failed_explanation_stores_its_reason(services: CommandServices) -> None:
    user_id = await register(services)
    decision = await seed_decision(services, user_id)
    explanation_id = await _request(services, user_id, decision.id)

    await _record(services, user_id, explanation_id, failure=ExplanationFailure.INVALID_ANSWER)

    (stored,) = await _explanations(services, user_id)
    assert stored.status is ExplanationStatus.FAILED
    assert stored.failure_reason is ExplanationFailure.INVALID_ANSWER
    assert stored.content is None


async def test_an_outcome_is_recorded_once(services: CommandServices) -> None:
    user_id = await register(services)
    decision = await seed_decision(services, user_id)
    explanation_id = await _request(services, user_id, decision.id)
    await _record(services, user_id, explanation_id, failure=ExplanationFailure.INVALID_ANSWER)

    with pytest.raises(TransitionNotAllowedError):
        await _record(services, user_id, explanation_id, content=_content(decision))


@pytest.mark.parametrize("given", ["both", "neither", "alias_only"])
async def test_an_outcome_is_content_or_a_reason(services: CommandServices, given: str) -> None:
    user_id = await register(services)
    decision = await seed_decision(services, user_id)
    explanation_id = await _request(services, user_id, decision.id)
    input: dict[str, Any] = {"explanation_id": str(explanation_id)}
    if given in {"both", "alias_only"}:
        input["verifier_alias"] = Alias.VERIFY.value
    if given == "both":
        input["content"] = _content(decision).model_dump(mode="json")
        input["failure_reason"] = ExplanationFailure.INVALID_ANSWER.value

    with pytest.raises(InvalidInputError):
        await _run(services, "record_explanation", user_id, input, actor=SYSTEM)


async def test_stored_citation_ids_are_refused(services: CommandServices) -> None:
    user_id = await register(services)
    decision = await seed_decision(services, user_id)
    explanation_id = await _request(services, user_id, decision.id)
    content = _content(decision, new_id())
    legal = content.legal_detail.claims[0]
    stored = legal.claim.evolve(
        citations=(SectionCitation(section_version_id=new_id(), citation_id=new_id()),)
    )
    content = content.evolve(
        legal_detail=content.legal_detail.evolve(claims=(legal.evolve(claim=stored),))
    )

    with pytest.raises(InvalidInputError):
        await _record(services, user_id, explanation_id, content=content)


async def test_only_the_explainer_job_records(services: CommandServices) -> None:
    user_id = await register(services)
    decision = await seed_decision(services, user_id)
    explanation_id = await _request(services, user_id, decision.id)

    with pytest.raises(ActorNotPermittedError):
        await _record(
            services,
            user_id,
            explanation_id,
            failure=ExplanationFailure.INVALID_ANSWER,
            actor=Actor.user(user_id),
        )
