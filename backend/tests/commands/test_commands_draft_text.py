"""generate_draft_text and record_draft_text (task 7.14; ADR-0025 and its amendment 2026-11-02),
and what an edit does to a drafted field.

Asking for the text marks the draft's text `preparing` and queues the drafter after commit; the
job stores the outcome once, through `record_draft_text`: the kept claims per drafted field, their
section citations as `verified`, the fields' text and the body rendered from them. An edit of a
drafted field makes it the user's text: its claims and citations are dropped.
"""

from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from command_support import (
    NOW,
    FixedClock,
    read_drafts,
    read_events,
    register,
    seed_decision,
    seed_draft,
    user_key,
)
from sqlalchemy import text

from corpus_support import seed_section_version
from raindeer.commands._draft_text import (
    DRAFT_JOB,
    DRAFT_TASK,
    REQUEUE_AFTER,
    drafter_lock,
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
from raindeer.db.repositories import CitationRepository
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
from raindeer.domain.drafts import DraftedField, DraftType
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import AppealType, BenefitCode
from raindeer.domain.models import AppealInstructions, Decision, Draft
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import (
    CitationStatus,
    DecisionStatus,
    DraftStatus,
    DraftTextFailure,
    DraftTextStatus,
)
from raindeer.domain.values import DateValue
from raindeer.drafts.catalog import draft_specs
from raindeer.drafts.render import draft_slots, render_body
from raindeer.llm.aliases import Alias
from raindeer.security.crypto import FieldCipher

SYSTEM = Actor.system(DRAFT_JOB)
AGENT = Actor.agent("test_agent")
BY_APPEAL = AppealInstructions(type=AppealType.APPEAL, recipient="TEST board", period_days=30)
APPEAL = draft_specs()[DraftType.APPEAL]
# Format byte, nonce and tag; the ciphertext itself is at least one byte of JSON (ADR-0009).
MIN_CIPHERTEXT_BYTES = 1 + 12 + 16 + 1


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


async def _appeal(services: CommandServices, user_id: UUID) -> tuple[Draft, Decision]:
    """An appeal draft from `create_draft`, and the housing allowance decision it appeals."""
    decision = await seed_decision(services, user_id, appeal=BY_APPEAL)
    source = {"type": "decision", "id": str(decision.id)}
    result = await _run(
        services, "create_draft", user_id, {"type": "appeal", "source_object": source}
    )
    return await _draft(services, user_id, result.objects[0].id), decision


async def _draft(services: CommandServices, user_id: UUID, draft_id: UUID) -> Draft:
    (draft,) = [d for d in await read_drafts(services, user_id) if d.id == draft_id]
    return draft


async def _generate(
    services: CommandServices, user_id: UUID, draft_id: UUID, actor: Actor | None = None
) -> CommandResult:
    return await _run(
        services, "generate_draft_text", user_id, {"draft_id": str(draft_id)}, actor=actor
    )


def _jobs(services: CommandServices) -> list[tuple[str, dict[str, str], str | None]]:
    assert isinstance(services.jobs, InMemoryJobQueue)
    return [(job.task, dict(job.args), job.lock) for job in services.jobs.jobs]


def _job(draft_id: UUID, user_id: UUID) -> tuple[str, dict[str, str], str]:
    return (
        DRAFT_TASK,
        {"draft_id": str(draft_id), "user_id": str(user_id)},
        drafter_lock(draft_id),
    )


def _legal(text: str, section_id: UUID) -> ShownClaim:
    return ShownClaim(
        claim=Claim(
            kind=ClaimKind.LEGAL,
            parts=(TextRun(text=text),),
            citations=(SectionCitation(section_version_id=section_id),),
        )
    )


def _dated(decision: Decision) -> ShownClaim:
    """A case claim naming the decision's date through a slot."""
    assert decision.decision_date is not None
    return ShownClaim(
        claim=Claim(
            kind=ClaimKind.CASE,
            parts=(
                TextRun(text="Päätös on annettu "),
                ValueSlot(slot="decision.decision_date", ref=decision.id),
                TextRun(text="."),
            ),
            citations=(ObjectCitation(object=ObjectRef(type=ObjectType.DECISION, id=decision.id)),),
        ),
        slots=(
            ResolvedSlot(
                slot="decision.decision_date",
                ref=decision.id,
                value=DateValue(value=decision.decision_date),
                provenance=ProvenanceKind.DOCUMENT,
            ),
        ),
    )


def _fields(decision: Decision, section_id: UUID) -> dict[str, Any]:
    """The appeal's two drafted fields, as the job sends them."""
    return {
        "demand": DraftedField(claims=(_legal("Vaadin päätöksen muuttamista.", section_id),)),
        "grounds": DraftedField(
            claims=(_dated(decision), _legal("Päätökseen saa hakea muutosta.", section_id)),
            removed_claims=2,
        ),
    }


async def _record(
    services: CommandServices,
    user_id: UUID,
    draft_id: UUID,
    *,
    fields: dict[str, Any] | None = None,
    failure: DraftTextFailure | None = None,
    actor: Actor = SYSTEM,
) -> CommandResult:
    input: dict[str, Any] = {"draft_id": str(draft_id)}
    if fields is not None:
        input["fields"] = {name: field.model_dump(mode="json") for name, field in fields.items()}
        input["verifier_alias"] = Alias.VERIFY.value
    if failure is not None:
        input["failure_reason"] = failure.value
    return await _run(services, "record_draft_text", user_id, input, actor=actor)


async def _section(services: CommandServices, key: str = "34") -> UUID:
    async with services.session_factory() as session, session.begin():
        return (await seed_section_version(session, "938/2014", key)).id


async def _citations(services: CommandServices, user_id: UUID) -> list[Any]:
    async with services.session_factory() as session:
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        return await CitationRepository(session, cipher).list()


async def _drafted_appeal(services: CommandServices, user_id: UUID) -> tuple[Draft, Decision, UUID]:
    """An appeal whose text the drafter stored."""
    draft, decision = await _appeal(services, user_id)
    section = await _section(services)
    await _generate(services, user_id, draft.id)
    await _record(services, user_id, draft.id, fields=_fields(decision, section))
    return await _draft(services, user_id, draft.id), decision, section


# --- generate_draft_text ------------------------------------------------------------------------


async def test_asking_marks_the_text_preparing_and_queues_the_drafter(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    draft, _ = await _appeal(services, user_id)

    result = await _generate(services, user_id, draft.id)

    (ref,) = result.objects
    assert (ref.type, ref.id, ref.status) == (ObjectType.DRAFT, draft.id, "drafting")
    stored = await _draft(services, user_id, draft.id)
    assert stored.text_status is DraftTextStatus.PREPARING
    assert stored.text_requested_at == NOW
    assert (stored.fields, stored.body, stored.drafted) == (draft.fields, draft.body, None)
    assert _jobs(services) == [_job(draft.id, user_id)]


async def test_a_ready_draft_is_being_written_again(services: CommandServices) -> None:
    user_id = await register(services)
    draft, _ = await _appeal(services, user_id)
    await _run(
        services, "advance_draft_status", user_id, {"draft_id": str(draft.id), "status": "ready"}
    )

    await _generate(services, user_id, draft.id)

    assert (await _draft(services, user_id, draft.id)).status is DraftStatus.DRAFTING


async def test_a_second_request_while_preparing_waits_for_the_first(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    draft, _ = await _appeal(services, user_id)
    await _generate(services, user_id, draft.id)

    await _generate(services, user_id, draft.id)

    assert _jobs(services) == [_job(draft.id, user_id)]


async def test_a_run_waiting_too_long_is_queued_again(services: CommandServices) -> None:
    user_id = await register(services)
    draft, _ = await _appeal(services, user_id)
    await _generate(services, user_id, draft.id)
    clock = services.clock
    assert isinstance(clock, FixedClock)
    clock.value += REQUEUE_AFTER

    await _generate(services, user_id, draft.id)

    assert _jobs(services) == [_job(draft.id, user_id)] * 2
    assert (await _draft(services, user_id, draft.id)).text_requested_at == clock.value
    # Asked for again from then on: a request soon after queues no third job.
    await _generate(services, user_id, draft.id)
    assert len(_jobs(services)) == 2


@pytest.mark.parametrize("outcome", ["ready", "failed"])
async def test_asking_again_after_an_outcome_runs_the_drafter_again(
    services: CommandServices, outcome: str
) -> None:
    user_id = await register(services)
    draft, decision = await _appeal(services, user_id)
    section = await _section(services)
    await _generate(services, user_id, draft.id)
    if outcome == "ready":
        await _record(services, user_id, draft.id, fields=_fields(decision, section))
    else:
        await _record(services, user_id, draft.id, failure=DraftTextFailure.MODELS_UNAVAILABLE)
    clock = services.clock
    assert isinstance(clock, FixedClock)
    clock.value += timedelta(minutes=1)

    await _generate(services, user_id, draft.id)

    stored = await _draft(services, user_id, draft.id)
    assert stored.text_status is DraftTextStatus.PREPARING
    assert stored.text_failure_reason is None
    assert stored.text_requested_at == clock.value
    assert len(_jobs(services)) == 2
    # The earlier run's text stays until the new one is stored.
    assert (stored.drafted is None) == (outcome == "failed")


async def test_a_type_without_drafted_fields_is_refused(services: CommandServices) -> None:
    user_id = await register(services)
    draft = await seed_draft(services, user_id)  # a data request: catalog text only

    with pytest.raises(InvalidInputError) as refused:
        await _generate(services, user_id, draft.id)

    assert refused.value.errors == [{"loc": ["draft_id"], "type": "nothing_to_draft"}]
    assert _jobs(services) == []


async def test_a_type_without_a_spec_is_refused(services: CommandServices) -> None:
    user_id = await register(services)
    draft = await seed_draft(services, user_id, type=DraftType.DECISION_GROUNDS_REQUEST)

    with pytest.raises(InvalidInputError) as refused:
        await _generate(services, user_id, draft.id)

    assert refused.value.errors == [{"loc": ["draft_id"], "type": "no_spec"}]


async def test_a_draft_without_its_required_source_is_refused(services: CommandServices) -> None:
    user_id = await register(services)
    # Written before the specs: an appeal with no decision behind it.
    draft = await seed_draft(services, user_id, type=DraftType.APPEAL)

    with pytest.raises(InvalidInputError) as refused:
        await _generate(services, user_id, draft.id)

    assert refused.value.errors == [{"loc": ["source_object"], "type": "missing"}]
    assert _jobs(services) == []


async def test_a_draft_whose_decision_left_force_is_refused(services: CommandServices) -> None:
    user_id = await register(services)
    decision = await seed_decision(
        services, user_id, appeal=BY_APPEAL, status=DecisionStatus.DISMISSED
    )
    source = ObjectRef(type=ObjectType.DECISION, id=decision.id)
    draft = await seed_draft(services, user_id, type=DraftType.APPEAL, source_object=source)

    with pytest.raises(InvalidInputError) as refused:
        await _generate(services, user_id, draft.id)

    assert refused.value.errors == [{"loc": ["source_object"], "type": "not_in_force"}]


@pytest.mark.parametrize(
    "status",
    [DraftStatus.SUBMITTED, DraftStatus.AWAITING, DraftStatus.ANSWERED, DraftStatus.DISCARDED],
)
async def test_a_closed_draft_is_not_written(
    services: CommandServices, status: DraftStatus
) -> None:
    user_id = await register(services)
    draft = await seed_draft(services, user_id, status, type=DraftType.APPEAL)

    with pytest.raises(TransitionNotAllowedError):
        await _generate(services, user_id, draft.id)


async def test_an_agents_call_runs_directly(services: CommandServices) -> None:
    user_id = await register(services)
    draft, _ = await _appeal(services, user_id)

    await _generate(services, user_id, draft.id, actor=AGENT)

    assert (await _draft(services, user_id, draft.id)).text_status is DraftTextStatus.PREPARING
    (*_, event) = await read_events(services, user_id)
    assert (event.command, event.actor_id) == ("generate_draft_text", "test_agent")


async def test_an_agent_may_not_replace_the_users_own_words(services: CommandServices) -> None:
    user_id = await register(services)
    draft, _ = await _appeal(services, user_id)
    edit = {"draft_id": str(draft.id), "fields": {"grounds": "TEST omat perustelut."}}
    await _run(services, "update_draft_fields", user_id, edit)

    with pytest.raises(InvalidInputError) as refused:
        await _generate(services, user_id, draft.id, actor=AGENT)

    assert refused.value.errors == [{"loc": ["draft_id"], "type": "user_text"}]
    # The user may: they asked for the replacement themself.
    await _generate(services, user_id, draft.id)
    assert (await _draft(services, user_id, draft.id)).text_status is DraftTextStatus.PREPARING


async def test_an_agent_may_ask_again_for_the_drafters_own_text(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    draft, _, _ = await _drafted_appeal(services, user_id)

    await _generate(services, user_id, draft.id, actor=AGENT)

    assert (await _draft(services, user_id, draft.id)).text_status is DraftTextStatus.PREPARING


async def test_the_system_may_not_ask(services: CommandServices) -> None:
    user_id = await register(services)
    draft, _ = await _appeal(services, user_id)

    with pytest.raises(ActorNotPermittedError):
        await _generate(services, user_id, draft.id, actor=SYSTEM)


async def test_another_users_draft_is_not_found(services: CommandServices) -> None:
    owner = await register(services)
    draft, _ = await _appeal(services, owner)
    other = await register(services)

    with pytest.raises(ObjectNotFoundError):
        await _generate(services, other, draft.id)


# --- record_draft_text --------------------------------------------------------------------------


async def test_the_kept_claims_become_the_fields_text_and_the_body(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    draft, decision, section = await _drafted_appeal(services, user_id)

    assert draft.text_status is DraftTextStatus.READY
    assert draft.status is DraftStatus.DRAFTING
    assert draft.fields["demand"] == "Vaadin päätöksen muuttamista (938/2014, 34 §)."
    assert draft.fields["grounds"] == (
        "Päätös on annettu 4.5.2026. Päätökseen saa hakea muutosta (938/2014, 34 §)."
    )
    expected = render_body(
        APPEAL, draft.language, draft.fields, draft_slots(decision), BenefitCode.HOUSING_ALLOWANCE
    )
    assert draft.body == expected
    assert draft.drafted is not None
    assert set(draft.drafted.fields) == {"demand", "grounds"}
    assert draft.drafted.removed_claims == 2
    # The stored citations, one per legal claim, verified by the verify alias and owned by the
    # draft; their ids are in the stored claims.
    citations = await _citations(services, user_id)
    assert len(citations) == 2
    owner = ObjectRef(type=ObjectType.DRAFT, id=draft.id)
    for citation in citations:
        assert (citation.owner, citation.section_version_id) == (owner, section)
        assert citation.status is CitationStatus.VERIFIED
        assert citation.verifier_alias == Alias.VERIFY.value
    stored_ids = {
        c.citation_id
        for shown in draft.drafted.claims()
        for c in shown.claim.citations
        if isinstance(c, SectionCitation)
    }
    assert stored_ids == {c.id for c in citations}


async def test_a_draft_marked_ready_meanwhile_is_being_written_again(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    draft, decision = await _appeal(services, user_id)
    section = await _section(services)
    await _generate(services, user_id, draft.id)
    await _run(
        services, "advance_draft_status", user_id, {"draft_id": str(draft.id), "status": "ready"}
    )

    await _record(services, user_id, draft.id, fields=_fields(decision, section))

    assert (await _draft(services, user_id, draft.id)).status is DraftStatus.DRAFTING


async def test_an_outcome_is_recorded_once(services: CommandServices) -> None:
    user_id = await register(services)
    draft, decision, section = await _drafted_appeal(services, user_id)

    with pytest.raises(TransitionNotAllowedError):
        await _record(services, user_id, draft.id, fields=_fields(decision, section))
    with pytest.raises(TransitionNotAllowedError):
        await _record(services, user_id, draft.id, failure=DraftTextFailure.DRAFTER_FAILED)
    assert len(await _citations(services, user_id)) == 2


async def test_nothing_is_recorded_before_a_request(services: CommandServices) -> None:
    user_id = await register(services)
    draft, decision = await _appeal(services, user_id)
    section = await _section(services)

    with pytest.raises(TransitionNotAllowedError):
        await _record(services, user_id, draft.id, fields=_fields(decision, section))


async def test_a_failure_keeps_the_fields_and_the_earlier_text(services: CommandServices) -> None:
    user_id = await register(services)
    drafted, _, _ = await _drafted_appeal(services, user_id)
    await _generate(services, user_id, drafted.id)

    await _record(services, user_id, drafted.id, failure=DraftTextFailure.INVALID_ANSWER)

    stored = await _draft(services, user_id, drafted.id)
    assert stored.text_status is DraftTextStatus.FAILED
    assert stored.text_failure_reason is DraftTextFailure.INVALID_ANSWER
    assert (stored.fields, stored.body, stored.drafted) == (
        drafted.fields,
        drafted.body,
        drafted.drafted,
    )


async def test_a_new_text_replaces_the_earlier_one_and_its_citations(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    drafted, decision, _ = await _drafted_appeal(services, user_id)
    other = await _section(services, "35")
    await _generate(services, user_id, drafted.id)
    fields = {
        "demand": DraftedField(claims=(_legal("Vaadin oikaisua.", other),)),
        "grounds": DraftedField(claims=(_dated(decision),)),
    }

    await _record(services, user_id, drafted.id, fields=fields)

    stored = await _draft(services, user_id, drafted.id)
    assert stored.fields["demand"] == "Vaadin oikaisua (938/2014, 35 §)."
    assert stored.fields["grounds"] == "Päätös on annettu 4.5.2026."
    assert stored.drafted is not None and stored.drafted.removed_claims == 0
    (citation,) = await _citations(services, user_id)
    assert citation.section_version_id == other


async def test_claims_past_a_fields_limit_are_left_out(services: CommandServices) -> None:
    user_id = await register(services)
    draft, decision = await _appeal(services, user_id)
    section = await _section(services)
    await _generate(services, user_id, draft.id)
    long = "Vaadin päätöksen muuttamista ja asian palauttamista Kelan uudelleen käsiteltäväksi. "
    claims = tuple(_legal(long * 3, section) for _ in range(10))
    fields = {
        "demand": DraftedField(claims=claims),
        "grounds": DraftedField(claims=(_dated(decision),)),
    }

    await _record(services, user_id, draft.id, fields=fields)

    stored = await _draft(services, user_id, draft.id)
    limit = APPEAL.field("demand").max_length
    assert limit is not None and len(stored.fields["demand"]) <= limit
    assert stored.drafted is not None
    kept = len(stored.drafted.fields["demand"].claims)
    assert 0 < kept < len(claims)
    assert stored.drafted.fields["demand"].removed_claims == len(claims) - kept
    assert len(await _citations(services, user_id)) == kept


async def test_a_required_field_with_no_claim_left_fails(services: CommandServices) -> None:
    user_id = await register(services)
    draft, decision = await _appeal(services, user_id)
    section = await _section(services)
    await _generate(services, user_id, draft.id)
    too_long = "Vaadin muutosta. " * 100  # past the demand's 1,500 characters
    fields = {
        "demand": DraftedField(claims=(_legal(too_long, section),)),
        "grounds": DraftedField(claims=(_dated(decision),)),
    }

    await _record(services, user_id, draft.id, fields=fields)

    stored = await _draft(services, user_id, draft.id)
    assert stored.text_status is DraftTextStatus.FAILED
    assert stored.text_failure_reason is DraftTextFailure.FIELD_REMOVED
    assert (stored.fields, stored.drafted) == (draft.fields, None)
    assert await _citations(services, user_id) == []


async def test_a_text_without_a_required_field_is_refused(services: CommandServices) -> None:
    user_id = await register(services)
    draft, decision = await _appeal(services, user_id)
    section = await _section(services)
    await _generate(services, user_id, draft.id)
    fields = _fields(decision, section)
    del fields["grounds"]

    with pytest.raises(InvalidInputError) as refused:
        await _record(services, user_id, draft.id, fields=fields)

    assert refused.value.errors == [{"loc": ["fields", "grounds"], "type": "missing"}]


@pytest.mark.parametrize("name", ["own_words", "decision_date", "nonsense"])
async def test_only_drafted_fields_are_recorded(services: CommandServices, name: str) -> None:
    user_id = await register(services)
    draft, decision = await _appeal(services, user_id)
    section = await _section(services)
    await _generate(services, user_id, draft.id)
    fields = _fields(decision, section) | {name: DraftedField(claims=(_dated(decision),))}

    with pytest.raises(InvalidInputError) as refused:
        await _record(services, user_id, draft.id, fields=fields)

    assert refused.value.errors == [{"loc": ["fields"], "type": "not_drafted"}]


@pytest.mark.parametrize("status", [DraftStatus.SUBMITTED, DraftStatus.DISCARDED])
async def test_a_draft_closed_meanwhile_keeps_its_fields(
    services: CommandServices, status: DraftStatus
) -> None:
    user_id = await register(services)
    draft, decision = await _appeal(services, user_id)
    section = await _section(services)
    await _generate(services, user_id, draft.id)
    if status is DraftStatus.SUBMITTED:
        for target in ("ready", "submitted"):
            input = {"draft_id": str(draft.id), "status": target}
            await _run(services, "advance_draft_status", user_id, input)
    else:
        await _run(services, "discard_draft", user_id, {"draft_id": str(draft.id)})

    await _record(services, user_id, draft.id, fields=_fields(decision, section))

    stored = await _draft(services, user_id, draft.id)
    assert stored.status is status
    assert stored.text_status is DraftTextStatus.FAILED
    assert stored.text_failure_reason is DraftTextFailure.DRAFT_CLOSED
    assert (stored.fields, stored.drafted) == (draft.fields, None)
    assert await _citations(services, user_id) == []


async def test_stored_citations_are_refused(services: CommandServices) -> None:
    user_id = await register(services)
    draft, decision = await _appeal(services, user_id)
    section = await _section(services)
    await _generate(services, user_id, draft.id)
    stored = SectionCitation(section_version_id=section, citation_id=new_id())
    claim = ShownClaim(
        claim=Claim(kind=ClaimKind.LEGAL, parts=(TextRun(text="Laki."),), citations=(stored,))
    )
    fields = _fields(decision, section) | {"demand": DraftedField(claims=(claim,))}

    with pytest.raises(InvalidInputError) as refused:
        await _record(services, user_id, draft.id, fields=fields)

    assert refused.value.errors == [{"loc": ["fields"], "type": "citations_stored"}]


async def test_only_the_system_records(services: CommandServices) -> None:
    user_id = await register(services)
    draft, _ = await _appeal(services, user_id)
    await _generate(services, user_id, draft.id)

    for actor in (Actor.user(user_id), AGENT):
        with pytest.raises(ActorNotPermittedError):
            await _record(
                services, user_id, draft.id, failure=DraftTextFailure.DRAFTER_FAILED, actor=actor
            )


async def test_the_drafted_claims_are_stored_as_ciphertext(services: CommandServices) -> None:
    user_id = await register(services)
    draft, _, _ = await _drafted_appeal(services, user_id)

    async with services.session_factory() as session:
        result = await session.execute(
            text("SELECT drafted, fields FROM drafts WHERE id = :id"), {"id": draft.id}
        )
        row = result.mappings().one()
    for column in ("drafted", "fields"):
        blob = bytes(row[column])
        assert len(blob) >= MIN_CIPHERTEXT_BYTES
        assert b"muutosta" not in blob
        assert b"decision.decision_date" not in blob


# --- an edit of a drafted field -----------------------------------------------------------------


async def test_an_edit_of_a_drafted_field_drops_its_claims_and_citations(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    draft, _, _ = await _drafted_appeal(services, user_id)
    before = await _citations(services, user_id)

    edit = {"draft_id": str(draft.id), "fields": {"demand": "TEST oma vaatimus."}}
    await _run(services, "update_draft_fields", user_id, edit)

    stored = await _draft(services, user_id, draft.id)
    assert stored.fields["demand"] == "TEST oma vaatimus."
    assert stored.drafted is not None and set(stored.drafted.fields) == {"grounds"}
    assert stored.drafted.removed_claims == 2
    demand_ids = {
        c.citation_id
        for shown in (draft.drafted.fields["demand"].claims if draft.drafted else ())
        for c in shown.claim.citations
        if isinstance(c, SectionCitation)
    }
    after = await _citations(services, user_id)
    assert {c.id for c in after} == {c.id for c in before} - demand_ids
    assert len(after) == 1
    assert stored.text_status is DraftTextStatus.READY


async def test_the_same_text_sent_again_keeps_the_claims(services: CommandServices) -> None:
    user_id = await register(services)
    draft, _, _ = await _drafted_appeal(services, user_id)

    same = {"draft_id": str(draft.id), "fields": {"demand": draft.fields["demand"]}}
    await _run(services, "update_draft_fields", user_id, same)

    stored = await _draft(services, user_id, draft.id)
    assert stored.drafted == draft.drafted
    assert len(await _citations(services, user_id)) == 2


async def test_an_edit_of_both_drafted_fields_leaves_no_drafted_text(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    draft, _, _ = await _drafted_appeal(services, user_id)

    fields = {"demand": "TEST vaatimus.", "grounds": "TEST perustelut."}
    await _run(
        services, "update_draft_fields", user_id, {"draft_id": str(draft.id), "fields": fields}
    )

    stored = await _draft(services, user_id, draft.id)
    assert stored.drafted is None
    assert await _citations(services, user_id) == []


async def test_a_drafted_field_takes_no_edit_while_the_drafter_writes(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    draft, _ = await _appeal(services, user_id)
    await _generate(services, user_id, draft.id)

    edit = {"draft_id": str(draft.id), "fields": {"grounds": "TEST perustelut."}}
    with pytest.raises(InvalidInputError) as refused:
        await _run(services, "update_draft_fields", user_id, edit)

    assert refused.value.errors == [{"loc": ["fields", "grounds"], "type": "text_preparing"}]
    # The user's own fields stay open.
    own = {"draft_id": str(draft.id), "fields": {"own_words": "TEST omin sanoin."}}
    await _run(services, "update_draft_fields", user_id, own)
    assert (await _draft(services, user_id, draft.id)).fields["own_words"] == "TEST omin sanoin."


def test_the_job_names() -> None:
    assert DRAFT_JOB == "drafter"
    assert DRAFT_TASK == "raindeer.worker.draft_text"
    assert drafter_lock(UUID(int=1)) == f"{DRAFT_TASK}:{UUID(int=1)}"
