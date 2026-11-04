"""create_draft, update_draft_fields and advance_draft_status.

Users and agents start drafts and fill in their fields; only the user moves a draft's status,
because only the user knows what they sent. The catalog specs bound the first two (task 7.10,
ADR-0025): the sources a type starts from, the fields and their limits, and the body rendered
from the template. The renderer and the field checks themselves are pinned in
`tests/drafts/test_drafts_render.py`.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
from command_support import (
    NOW,
    SENTINEL,
    read_drafts,
    read_events,
    read_findings,
    register,
    seed_decision,
    seed_draft,
    seed_source,
    user_key,
)
from sqlalchemy import text

from raindeer.commands._framework import (
    Actor,
    ActorNotPermittedError,
    CommandResult,
    CommandServices,
    InvalidInputError,
    ObjectNotFoundError,
    TransitionNotAllowedError,
    dispatch,
)
from raindeer.db.repositories import DecisionRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.drafts import DraftType
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import AppealType, BenefitCode, Locale
from raindeer.domain.models import AppealInstructions, Decision, Draft
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import DecisionStatus, DraftStatus
from raindeer.drafts.catalog import draft_specs
from raindeer.drafts.render import draft_slots, render_body
from raindeer.security.crypto import FieldCipher

COMMANDS = ["create_draft", "update_draft_fields", "advance_draft_status"]
# Each command with the actors that may call it.
CALLS = [
    ("create_draft", "user"),
    ("create_draft", "agent"),
    ("update_draft_fields", "user"),
    ("update_draft_fields", "agent"),
    ("advance_draft_status", "user"),
]
LATER = NOW + timedelta(minutes=5)
AGENT = Actor.agent("test_agent")
# Format byte, nonce and tag; the ciphertext itself is at least one byte of JSON (ADR-0009).
MIN_CIPHERTEXT_BYTES = 1 + 12 + 16 + 1

_DRAFTING, _READY, _SUBMITTED, _AWAITING, _ANSWERED, _DISCARDED = (
    DraftStatus.DRAFTING,
    DraftStatus.READY,
    DraftStatus.SUBMITTED,
    DraftStatus.AWAITING,
    DraftStatus.ANSWERED,
    DraftStatus.DISCARDED,
)
# The steps `advance_draft_status` takes; every other pair of statuses is refused.
STEPS = {
    (_DRAFTING, _READY),
    (_READY, _DRAFTING),
    (_READY, _SUBMITTED),
    (_SUBMITTED, _AWAITING),
    (_AWAITING, _ANSWERED),
}
PAIRS = [(before, target) for before in DraftStatus for target in DraftStatus]
# The draft's status before an edit, and after it; None where the edit is refused.
EDITS: list[tuple[DraftStatus, DraftStatus | None]] = [
    (_DRAFTING, _DRAFTING),
    (_READY, _DRAFTING),
    (_SUBMITTED, None),
    (_AWAITING, None),
    (_ANSWERED, None),
    (_DISCARDED, None),
]
# Every object type, and whether a draft can start from it (owner's decision, 2026-09-30).
SOURCE_TYPES: dict[ObjectType, bool] = {
    ObjectType.USER: False,
    ObjectType.DOCUMENT: True,
    ObjectType.EXTRACTION: False,
    ObjectType.FACT: True,
    ObjectType.DECISION: True,
    ObjectType.BENEFIT: True,
    ObjectType.DEADLINE: True,
    ObjectType.OBLIGATION: True,
    ObjectType.FINDING: True,
    ObjectType.SCENARIO: True,
    ObjectType.DRAFT: False,
    ObjectType.CITATION: False,
    ObjectType.EVENT: False,
    ObjectType.NOTIFICATION: False,
    ObjectType.CHAT_MESSAGE: False,
    ObjectType.EXPLANATION: False,
}
SOURCES = [type for type, allowed in SOURCE_TYPES.items() if allowed]
NOT_SOURCES = [type for type, allowed in SOURCE_TYPES.items() if not allowed]
SPECS = draft_specs()
WITHOUT_SPEC = [type for type in DraftType if type not in SPECS]
# Appeal instructions as the review stores them; the recipient is test text.
BY_APPEAL = AppealInstructions(type=AppealType.APPEAL, recipient="TEST board", period_days=30)
BY_RECONSIDERATION = AppealInstructions(
    type=AppealType.RECONSIDERATION, recipient="TEST Kela", period_days=30
)


async def _run(
    services: CommandServices,
    command: str,
    user_id: UUID,
    input: dict[str, Any],
    *,
    actor: Actor | None = None,
    key: UUID | None = None,
) -> CommandResult:
    return await dispatch(
        services,
        command,
        input,
        actor=actor or Actor.user(user_id),
        user_id=user_id,
        idempotency_key=key or new_id(),
    )


def _actor(by: str, user_id: UUID) -> Actor:
    return AGENT if by == "agent" else Actor.user(user_id)


def _on(command: str, draft_id: UUID) -> dict[str, Any]:
    """An input for a command that works on an existing draft."""
    if command == "update_draft_fields":
        # A choice of the seeded data request: users and agents may both make it.
        return {"draft_id": str(draft_id), "fields": {"reply_format": "paper"}}
    return {"draft_id": str(draft_id), "status": "ready"}


async def _accepted(services: CommandServices, user_id: UUID, command: str) -> dict[str, Any]:
    """An input the command accepts, with the draft it needs."""
    if command == "create_draft":
        return {"type": "data_request"}
    return _on(command, (await seed_draft(services, user_id)).id)


def _source(ref: ObjectRef) -> dict[str, str]:
    return {"type": ref.type.value, "id": str(ref.id)}


def _draft_ref(draft: Draft) -> ResultRef:
    return ResultRef(type=ObjectType.DRAFT, id=draft.id, status=draft.status.value)


def _body(draft: Draft, decision: Decision | None = None) -> str:
    """The body the commands render for the draft as it is."""
    slots = {} if decision is None else draft_slots(decision)
    benefit = None if decision is None else decision.benefit
    return render_body(SPECS[draft.type], draft.language, draft.fields, slots, benefit)


async def _appealable(services: CommandServices, user_id: UUID, **fields: Any) -> Decision:
    """A housing allowance decision in force, appealed by valitus."""
    return await seed_decision(services, user_id, **({"appeal": BY_APPEAL} | fields))


def _decision_source(decision: Decision) -> dict[str, str]:
    return {"type": "decision", "id": str(decision.id)}


async def _appeal(services: CommandServices, user_id: UUID) -> tuple[Draft, Decision]:
    """An appeal draft from `create_draft`, and its source decision."""
    decision = await _appealable(services, user_id)
    input = {"type": "appeal", "source_object": _decision_source(decision)}
    result = await _run(services, "create_draft", user_id, input)
    (draft,) = [d for d in await read_drafts(services, user_id) if d.id == result.objects[0].id]
    return draft, decision


async def _set_language(services: CommandServices, user_id: UUID, locale: str) -> None:
    await _run(services, "update_preferences", user_id, {"locale": locale})


async def _update_decision(
    services: CommandServices, user_id: UUID, decision: Decision, **fields: Any
) -> Decision:
    changed = decision.evolve(**fields)
    async with services.session_factory() as session, session.begin():
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        await DecisionRepository(session, cipher).update(changed)
    return changed


async def _commands(services: CommandServices, user_id: UUID) -> list[str]:
    return [event.command for event in await read_events(services, user_id)]


async def _raw_draft(services: CommandServices, draft_id: UUID) -> Any:
    async with services.session_factory() as session:
        result = await session.execute(
            text("SELECT fields, body, translation FROM drafts WHERE id = :id"), {"id": draft_id}
        )
        return result.mappings().one()


# --- create_draft ---------------------------------------------------------------------------


async def test_create_draft_starts_a_draft_with_its_letter(services: CommandServices) -> None:
    user_id = await register(services)

    result = await _run(services, "create_draft", user_id, {"type": "data_request"})

    (ref,) = result.objects
    expected = Draft(
        id=ref.id,
        user_id=user_id,
        origin_event_id=result.event_id,
        created_at=NOW,
        updated_at=NOW,
        type=DraftType.DATA_REQUEST,
        language=Locale.FI,
        status=DraftStatus.DRAFTING,
    )
    expected = expected.evolve(body=_body(expected))
    assert await read_drafts(services, user_id) == [expected]
    # Nothing is filled in or sent yet, and the reply date is the deadline engine's (phase 4).
    assert (expected.fields, expected.translation) == ({}, None)
    assert expected.body is not None and expected.body.startswith("TIETOPYYNTÖ\n")
    assert (expected.source_object, expected.submitted_at, expected.reply_due) == (None, None, None)
    assert ref == _draft_ref(expected)


@pytest.mark.parametrize("type", WITHOUT_SPEC)
async def test_a_type_without_a_spec_is_refused(services: CommandServices, type: DraftType) -> None:
    user_id = await register(services)

    with pytest.raises(InvalidInputError) as refused:
        await _run(services, "create_draft", user_id, {"type": type.value})

    assert refused.value.errors == [{"loc": ["type"], "type": "no_spec"}]
    assert await read_drafts(services, user_id) == []


async def test_an_appeal_starts_from_the_decision_it_appeals(services: CommandServices) -> None:
    user_id = await register(services)

    draft, decision = await _appeal(services, user_id)

    assert (draft.type, draft.language) == (DraftType.APPEAL, Locale.FI)
    assert draft.source_object == ObjectRef(type=ObjectType.DECISION, id=decision.id)
    # The slot and the benefit come from the decision; the rest waits for the user.
    assert draft.body == _body(draft, decision)
    assert draft.body is not None
    assert "Päätöksen päivämäärä: 4.5.2026\n" in draft.body
    assert "Etuus: yleinen asumistuki\n" in draft.body


@pytest.mark.parametrize(
    ("appeal", "benefit", "expected"),
    [
        (BY_APPEAL, BenefitCode.HOUSING_ALLOWANCE, DraftType.APPEAL),
        (BY_APPEAL, BenefitCode.YLEISTUKI, DraftType.APPEAL),
        (BY_RECONSIDERATION, BenefitCode.TOIMEENTULOTUKI, DraftType.RECONSIDERATION_REQUEST),
    ],
)
async def test_the_appeal_of_a_decision_follows_its_appeal_route(
    services: CommandServices,
    appeal: AppealInstructions,
    benefit: BenefitCode,
    expected: DraftType,
) -> None:
    user_id = await register(services)
    decision = await seed_decision(services, user_id, appeal=appeal, benefit=benefit)

    await _run(services, "create_draft", user_id, {"source_object": _decision_source(decision)})

    (draft,) = await read_drafts(services, user_id)
    assert draft.type is expected


# Each refused start: the type, the source decision's changes from an appealable housing
# allowance decision in force (None: no source), and the error.
REFUSED_STARTS: list[tuple[str | None, dict[str, Any] | None, dict[str, Any]]] = [
    ("data_request", {}, {"loc": ["source_object"], "type": "not_allowed"}),
    ("appeal", None, {"loc": ["source_object"], "type": "missing"}),
    ("change_report", None, {"loc": ["source_object"], "type": "missing"}),
    ("appeal", {"appeal": None}, {"loc": ["source_object"], "type": "wrong_appeal_route"}),
    (
        "appeal",
        {"appeal": BY_RECONSIDERATION},
        {"loc": ["source_object"], "type": "wrong_appeal_route"},
    ),
    (
        "reconsideration_request",
        {"appeal": BY_RECONSIDERATION},
        {"loc": ["source_object"], "type": "benefit_not_covered"},
    ),
    (
        "appeal",
        {"benefit": BenefitCode.TOIMEENTULOTUKI},
        {"loc": ["source_object"], "type": "benefit_not_covered"},
    ),
    (
        "change_report",
        {"benefit": BenefitCode.OTHER},
        {"loc": ["source_object"], "type": "benefit_not_covered"},
    ),
    (
        "appeal",
        {"status": DecisionStatus.PROPOSED},
        {"loc": ["source_object"], "type": "not_in_force"},
    ),
    (
        "change_report",
        {"status": DecisionStatus.DISMISSED},
        {"loc": ["source_object"], "type": "not_in_force"},
    ),
    (None, None, {"loc": ["type"], "type": "needs_a_decision"}),
    (None, {"appeal": None}, {"loc": ["source_object"], "type": "no_appeal_route"}),
]


@pytest.mark.parametrize("by", ["user", "agent"])
@pytest.mark.parametrize(("type", "decision", "error"), REFUSED_STARTS)
async def test_a_draft_starts_only_from_what_its_spec_takes(
    services: CommandServices,
    type: str | None,
    decision: dict[str, Any] | None,
    error: dict[str, Any],
    by: str,
) -> None:
    user_id = await register(services)
    input: dict[str, Any] = {} if type is None else {"type": type}
    if decision is not None:
        source = await _appealable(services, user_id, **decision)
        input["source_object"] = _decision_source(source)

    with pytest.raises(InvalidInputError) as refused:
        await _run(services, "create_draft", user_id, input, actor=_actor(by, user_id))

    # Located, never quoting the input (ADR-0008).
    assert refused.value.errors == [error]
    assert await read_drafts(services, user_id) == []
    assert await _commands(services, user_id) == ["register_user"]


async def test_a_superseded_decision_can_still_be_appealed(services: CommandServices) -> None:
    user_id = await register(services)
    decision = await _appealable(services, user_id, status=DecisionStatus.SUPERSEDED)

    await _run(services, "create_draft", user_id, {"source_object": _decision_source(decision)})

    (draft,) = await read_drafts(services, user_id)
    assert (draft.type, draft.body) == (DraftType.APPEAL, _body(draft, decision))


@pytest.mark.parametrize("type", [t for t in SOURCES if t is not ObjectType.DECISION])
async def test_the_specs_start_only_from_decisions(
    services: CommandServices, type: ObjectType
) -> None:
    user_id = await register(services)
    source = await seed_source(services, user_id, type)

    with pytest.raises(InvalidInputError) as refused:
        await _run(
            services,
            "create_draft",
            user_id,
            {"type": "change_report", "source_object": _source(source)},
        )

    assert refused.value.errors == [{"loc": ["source_object", "type"], "type": "not_allowed"}]
    assert await read_drafts(services, user_id) == []


@pytest.mark.parametrize(
    ("locale", "given", "expected"),
    [
        ("fi", None, Locale.FI),
        ("sv", None, Locale.SV),
        # English isn't a letter language: the spec's first one.
        ("en", None, Locale.FI),
        ("fi", "sv", Locale.SV),
        ("sv", "fi", Locale.FI),
    ],
)
async def test_the_letters_language(
    services: CommandServices, locale: str, given: str | None, expected: Locale
) -> None:
    user_id = await register(services)
    await _set_language(services, user_id, locale)
    input = {"type": "data_request"} | ({} if given is None else {"language": given})

    await _run(services, "create_draft", user_id, input)

    (draft,) = await read_drafts(services, user_id)
    assert draft.language is expected
    assert draft.body == _body(draft)


async def test_a_language_the_spec_has_no_template_in_is_refused(
    services: CommandServices,
) -> None:
    user_id = await register(services)

    with pytest.raises(InvalidInputError) as refused:
        await _run(services, "create_draft", user_id, {"type": "data_request", "language": "en"})

    assert refused.value.errors == [{"loc": ["language"], "type": "not_offered"}]
    assert await read_drafts(services, user_id) == []


async def test_each_call_starts_its_own_draft(services: CommandServices) -> None:
    user_id = await register(services)

    first = await _run(services, "create_draft", user_id, {"type": "data_request"})
    second = await _run(services, "create_draft", user_id, {"type": "data_request"})

    drafts = await read_drafts(services, user_id)
    assert [draft.id for draft in drafts] == [first.objects[0].id, second.objects[0].id]


def test_the_source_table_covers_every_object_type() -> None:
    assert set(SOURCE_TYPES) == set(ObjectType)


async def test_a_draft_can_start_from_the_users_own_decision(services: CommandServices) -> None:
    user_id = await register(services)
    source = await seed_source(services, user_id, ObjectType.DECISION)

    result = await _run(
        services,
        "create_draft",
        user_id,
        {"type": "change_report", "source_object": _source(source)},
    )

    (draft,) = await read_drafts(services, user_id)
    assert draft.source_object == source
    assert result.objects == (_draft_ref(draft),)


@pytest.mark.parametrize("type", NOT_SOURCES)
async def test_other_object_types_are_not_a_source(
    services: CommandServices, type: ObjectType
) -> None:
    user_id = await register(services)
    # Objects that do exist and are the user's own are refused as well.
    draft = await seed_draft(services, user_id)
    existing = {ObjectType.USER: user_id, ObjectType.DRAFT: draft.id}
    source = {"type": type.value, "id": str(existing.get(type, new_id()))}

    with pytest.raises(InvalidInputError) as refused:
        await _run(
            services, "create_draft", user_id, {"type": "data_request", "source_object": source}
        )

    assert refused.value.errors == [{"loc": ["source_object", "type"], "type": "literal_error"}]
    assert await read_drafts(services, user_id) == [draft]
    assert await _commands(services, user_id) == ["register_user"]


@pytest.mark.parametrize("by", ["user", "agent"])
@pytest.mark.parametrize("type", SOURCES)
async def test_another_users_source_is_not_found(
    services: CommandServices, type: ObjectType, by: str
) -> None:
    user_id = await register(services)
    other_id = await register(services)
    foreign = await seed_source(services, other_id, type)

    with pytest.raises(ObjectNotFoundError):
        await _run(
            services,
            "create_draft",
            user_id,
            {"type": "reconsideration_request", "source_object": _source(foreign)},
            actor=_actor(by, user_id),
        )

    assert await read_drafts(services, user_id) == []
    assert await read_drafts(services, other_id) == []
    assert await _commands(services, user_id) == ["register_user"]


@pytest.mark.parametrize("type", SOURCES)
async def test_unknown_source_is_not_found(services: CommandServices, type: ObjectType) -> None:
    user_id = await register(services)
    source = {"type": type.value, "id": str(new_id())}

    with pytest.raises(ObjectNotFoundError):
        await _run(
            services, "create_draft", user_id, {"type": "data_request", "source_object": source}
        )

    assert await read_drafts(services, user_id) == []


async def test_a_source_is_looked_up_as_its_own_type(services: CommandServices) -> None:
    user_id = await register(services)
    fact = await seed_source(services, user_id, ObjectType.FACT)

    with pytest.raises(ObjectNotFoundError):
        await _run(
            services,
            "create_draft",
            user_id,
            {"type": "data_request", "source_object": {"type": "decision", "id": str(fact.id)}},
        )


async def test_an_agents_create_draft_runs_directly(services: CommandServices) -> None:
    user_id = await register(services)
    source = await seed_source(services, user_id, ObjectType.DECISION)

    result = await _run(
        services,
        "create_draft",
        user_id,
        {"type": "change_report", "source_object": _source(source)},
        actor=AGENT,
    )

    (draft,) = await read_drafts(services, user_id)
    assert (draft.status, draft.source_object) == (DraftStatus.DRAFTING, source)
    assert draft.origin_event_id == result.event_id
    assert result.objects == (_draft_ref(draft),)
    # Executed, not proposed: nothing waits in the inbox for the user to accept.
    assert await read_findings(services, user_id) == []
    event = (await read_events(services, user_id))[-1]
    assert (event.command, event.actor_kind, event.actor_id) == (
        "create_draft",
        ActorKind.AGENT,
        "test_agent",
    )


# --- update_draft_fields --------------------------------------------------------------------


def test_the_edit_table_covers_every_status() -> None:
    assert [before for before, _ in EDITS] == list(DraftStatus)


# What each caller changes in a data request: the user writes, an agent only chooses.
EDITORS = {
    "user": {"own_words": "TEST new", "recipient": ""},
    "agent": {"reply_format": "electronic", "recipient": ""},
}


@pytest.mark.parametrize("by", ["user", "agent"])
@pytest.mark.parametrize(("before", "after"), EDITS)
async def test_editing_fields(
    services: CommandServices, before: DraftStatus, after: DraftStatus | None, by: str
) -> None:
    user_id = await register(services)
    stored = {"own_words": "TEST old", "reply_format": "paper", "recipient": "kela"}
    draft = await seed_draft(services, user_id, before, fields=stored)
    services.clock.value = LATER  # type: ignore[attr-defined]
    input = {"draft_id": str(draft.id), "fields": EDITORS[by]}

    if after is None:
        # From submitted on, the fields are what the user sent.
        with pytest.raises(TransitionNotAllowedError):
            await _run(services, "update_draft_fields", user_id, input, actor=_actor(by, user_id))
        assert await read_drafts(services, user_id) == [draft]
        assert await _commands(services, user_id) == ["register_user"]
        return

    result = await _run(services, "update_draft_fields", user_id, input, actor=_actor(by, user_id))

    # A merge: fields that aren't named stay, and an empty text clears a field, a choice too.
    changed = draft.evolve(fields=stored | EDITORS[by], status=after, updated_at=LATER)
    changed = changed.evolve(body=_body(changed))
    assert await read_drafts(services, user_id) == [changed]
    assert result.objects == (_draft_ref(changed),)
    assert await read_findings(services, user_id) == []


async def test_every_field_at_its_limit_is_accepted(services: CommandServices) -> None:
    user_id = await register(services)
    draft, _ = await _appeal(services, user_id)
    spec = SPECS[DraftType.APPEAL]
    fields = {f.name: "x" * f.max_length for f in spec.fields if f.max_length is not None}

    await _run(
        services, "update_draft_fields", user_id, {"draft_id": str(draft.id), "fields": fields}
    )

    (stored,) = await read_drafts(services, user_id)
    assert stored.fields == fields


# Each refused edit of an appeal, and its errors: located by the spec field's name, or at
# `fields` alone for a name the spec doesn't have.
REFUSED_EDITS: list[tuple[str, dict[str, str], list[dict[str, Any]]]] = [
    ("user", {"reason": "TEST"}, [{"loc": ["fields"], "type": "unknown_field"}]),
    (
        "user",
        {"decision_date": "TEST"},
        [{"loc": ["fields", "decision_date"], "type": "slot_field"}],
    ),
    ("user", {"demand": "x" * 1501}, [{"loc": ["fields", "demand"], "type": "too_long"}]),
    (
        "user",
        {"grounds": "x" * 6001, "attachments": "x" * 1001},
        [
            {"loc": ["fields", "grounds"], "type": "too_long"},
            {"loc": ["fields", "attachments"], "type": "too_long"},
        ],
    ),
    ("agent", {"grounds": "TEST"}, [{"loc": ["fields", "grounds"], "type": "agent_choice_only"}]),
    (
        "agent",
        {"own_words": ""},
        [{"loc": ["fields", "own_words"], "type": "agent_choice_only"}],
    ),
]


@pytest.mark.parametrize(("by", "fields", "errors"), REFUSED_EDITS)
async def test_a_draft_takes_only_its_specs_fields(
    services: CommandServices, by: str, fields: dict[str, str], errors: list[dict[str, Any]]
) -> None:
    user_id = await register(services)
    draft, _ = await _appeal(services, user_id)

    with pytest.raises(InvalidInputError) as refused:
        await _run(
            services,
            "update_draft_fields",
            user_id,
            {"draft_id": str(draft.id), "fields": fields},
            actor=_actor(by, user_id),
        )

    assert refused.value.errors == errors
    assert await read_drafts(services, user_id) == [draft]
    assert await _commands(services, user_id) == ["register_user", "create_draft"]


async def test_a_choice_takes_only_its_codes(services: CommandServices) -> None:
    user_id = await register(services)
    draft = await seed_draft(services, user_id)

    with pytest.raises(InvalidInputError) as refused:
        await _run(
            services,
            "update_draft_fields",
            user_id,
            {"draft_id": str(draft.id), "fields": {"reply_format": "fax"}},
            actor=AGENT,
        )

    assert refused.value.errors == [{"loc": ["fields", "reply_format"], "type": "unknown_code"}]
    assert await read_drafts(services, user_id) == [draft]


async def test_an_agent_may_choose_the_recipient(services: CommandServices) -> None:
    user_id = await register(services)
    draft = await seed_draft(services, user_id)

    await _run(
        services,
        "update_draft_fields",
        user_id,
        {"draft_id": str(draft.id), "fields": {"recipient": "tax_administration"}},
        actor=AGENT,
    )

    (stored,) = await read_drafts(services, user_id)
    assert stored.body is not None and "Vastaanottaja: Verohallinto\n" in stored.body


@pytest.mark.parametrize("type", WITHOUT_SPEC)
async def test_a_draft_from_before_the_specs_takes_no_fields(
    services: CommandServices, type: DraftType
) -> None:
    user_id = await register(services)
    draft = await seed_draft(services, user_id, type=type)

    with pytest.raises(InvalidInputError) as refused:
        await _run(services, "update_draft_fields", user_id, _on("update_draft_fields", draft.id))

    assert refused.value.errors == [{"loc": ["fields"], "type": "no_spec"}]
    assert await read_drafts(services, user_id) == [draft]


async def test_a_draft_its_spec_no_longer_fits_takes_no_edits(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    # Started before the specs without a source, and from a decision that has since changed.
    sourceless = await seed_draft(services, user_id, type=DraftType.CHANGE_REPORT)
    changed, decision = await _appeal(services, user_id)
    await _update_decision(services, user_id, decision, benefit=BenefitCode.OTHER)
    before = await read_drafts(services, user_id)

    for draft in (sourceless, changed):
        with pytest.raises(InvalidInputError) as refused:
            await _run(
                services,
                "update_draft_fields",
                user_id,
                {"draft_id": str(draft.id), "fields": {"attachments": "TEST"}},
            )
        assert refused.value.errors == [{"loc": ["draft_id"], "type": "outdated_draft"}]

    assert await read_drafts(services, user_id) == before


async def test_the_body_follows_every_edit(services: CommandServices) -> None:
    user_id = await register(services)
    draft, decision = await _appeal(services, user_id)
    edits = [
        {"demand": "TEST demand", "grounds": "TEST grounds"},
        # An optional field gets its line once it has text, and loses it when emptied.
        {"own_words": "TEST own words"},
        {"own_words": ""},
        {"demand": "TEST other demand"},
    ]
    expected_lines = [
        ("Vaatimukset\nTEST demand\n", None),
        ("TEST grounds\n\nTEST own words\n\nLiitteet", None),
        ("TEST grounds\n\nLiitteet", "TEST own words"),
        ("Vaatimukset\nTEST other demand\n", "TEST demand\n"),
    ]

    for edit, (shown, gone) in zip(edits, expected_lines, strict=True):
        await _run(
            services, "update_draft_fields", user_id, {"draft_id": str(draft.id), "fields": edit}
        )
        (stored,) = await read_drafts(services, user_id)
        assert stored.body == _body(stored, decision)
        assert stored.body is not None and shown in stored.body
        assert gone is None or gone not in stored.body


async def test_slots_are_read_from_the_source_decision_as_it_is_now(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    draft, decision = await _appeal(services, user_id)
    # The user corrected the decision's date in the review after the draft was started.
    decision = await _update_decision(
        services, user_id, decision, decision_date=date(2026, 5, 6), benefit=BenefitCode.YLEISTUKI
    )

    await _run(
        services,
        "update_draft_fields",
        user_id,
        {"draft_id": str(draft.id), "fields": {"demand": "TEST"}},
    )

    (stored,) = await read_drafts(services, user_id)
    assert stored.body == _body(stored, decision)
    assert stored.body is not None
    assert "Päätöksen päivämäärä: 6.5.2026\n" in stored.body
    assert "Etuus: yleistuki\n" in stored.body


async def test_a_swedish_draft_is_rendered_in_swedish(services: CommandServices) -> None:
    user_id = await register(services)
    await _set_language(services, user_id, "sv")
    decision = await _appealable(services, user_id)
    input = {"type": "appeal", "source_object": _decision_source(decision)}
    created = await _run(services, "create_draft", user_id, input)

    await _run(
        services,
        "update_draft_fields",
        user_id,
        {"draft_id": str(created.objects[0].id), "fields": {"demand": "TEST yrkande"}},
    )

    (stored,) = await read_drafts(services, user_id)
    assert stored.language is Locale.SV
    assert stored.body is not None and stored.body.startswith("BESVÄR\n")
    assert "Yrkanden\nTEST yrkande\n" in stored.body
    assert "Beslutets datum: 4.5.2026\n" in stored.body


@pytest.mark.parametrize(
    "fields",
    [
        {},
        {"Reason": "x"},
        {"1st": "x"},
        {"": "x"},
        {"two words": "x"},
        {"a" * 65: "x"},
        {SENTINEL: "x"},
        {"reason": 12},
        {"reason": None},
        {"reason": [SENTINEL]},
        {"reason": {"text": SENTINEL}},
        {"reason": "x" * 10_001},
        {SENTINEL: 12, "reason": "x"},
        {f"field_{n}": "x" for n in range(51)},
    ],
)
async def test_a_refused_field_map_is_not_quoted(
    services: CommandServices, fields: dict[str, Any]
) -> None:
    user_id = await register(services)
    draft = await seed_draft(services, user_id)

    with pytest.raises(InvalidInputError) as refused:
        await _run(
            services, "update_draft_fields", user_id, {"draft_id": str(draft.id), "fields": fields}
        )

    # The map as a whole, never one of its names: those are whatever the client sent.
    assert refused.value.errors == [{"loc": ["fields"], "type": "value_error"}]
    assert await read_drafts(services, user_id) == [draft]


# --- advance_draft_status -------------------------------------------------------------------


@pytest.mark.parametrize(("before", "target"), PAIRS)
async def test_transitions(
    services: CommandServices, before: DraftStatus, target: DraftStatus
) -> None:
    user_id = await register(services)
    # Not a data request: its reply date is pinned below.
    draft = await seed_draft(
        services, user_id, before, type=DraftType.CHANGE_REPORT, fields={"reason": "TEST text"}
    )
    services.clock.value = LATER  # type: ignore[attr-defined]
    input = {"draft_id": str(draft.id), "status": target.value}

    if target is _DISCARDED:
        # Only discard_draft discards, so its proposals and the inbox stay in step.
        with pytest.raises(InvalidInputError):
            await _run(services, "advance_draft_status", user_id, input)
        assert await read_drafts(services, user_id) == [draft]
        return
    if (before, target) not in STEPS:
        with pytest.raises(TransitionNotAllowedError):
            await _run(services, "advance_draft_status", user_id, input)
        assert await read_drafts(services, user_id) == [draft]
        assert await _commands(services, user_id) == ["register_user"]
        return

    result = await _run(services, "advance_draft_status", user_id, input)

    # The time of submitting is taken once, from the clock, and kept from then on.
    submitted_at = LATER if target is _SUBMITTED else draft.submitted_at
    changed = draft.evolve(status=target, submitted_at=submitted_at, updated_at=LATER)
    assert await read_drafts(services, user_id) == [changed]
    assert changed.reply_due is None
    assert result.objects == (_draft_ref(changed),)


async def test_a_submitted_data_request_gets_its_reply_date(services: CommandServices) -> None:
    user_id = await register(services)
    draft = await seed_draft(services, user_id, _READY, type=DraftType.DATA_REQUEST)
    steps = [(_SUBMITTED, LATER), (_AWAITING, LATER + timedelta(days=40)), (_ANSWERED, None)]

    for status, when in steps:
        if when is not None:
            services.clock.value = when  # type: ignore[attr-defined]
        input = {"draft_id": str(draft.id), "status": status.value}
        await _run(services, "advance_draft_status", user_id, input)
        # Submitted Tuesday 29 September 2026 (Helsinki): one month, Thursday 29 October (GDPR
        # art. 12(3), task 4.11). The later steps keep it.
        [stored] = await read_drafts(services, user_id)
        assert (stored.status, stored.reply_due) == (status, date(2026, 10, 29))


async def test_the_reply_date_counts_from_the_helsinki_day(services: CommandServices) -> None:
    user_id = await register(services)
    draft = await seed_draft(services, user_id, _READY, type=DraftType.DATA_REQUEST)
    # Saturday 31 October 2026, 22:30 UTC, is Sunday 1 November in Helsinki: Tuesday 1 December,
    # not Monday 30 November.
    services.clock.value = datetime(2026, 10, 31, 22, 30, tzinfo=UTC)  # type: ignore[attr-defined]
    input = {"draft_id": str(draft.id), "status": "submitted"}

    await _run(services, "advance_draft_status", user_id, input)

    [stored] = await read_drafts(services, user_id)
    assert stored.reply_due == date(2026, 12, 1)


@pytest.mark.parametrize("type", [t for t in DraftType if t is not DraftType.DATA_REQUEST])
async def test_other_submitted_drafts_have_no_reply_date(
    services: CommandServices, type: DraftType
) -> None:
    user_id = await register(services)
    draft = await seed_draft(services, user_id, _READY, type=type)
    services.clock.value = LATER  # type: ignore[attr-defined]
    input = {"draft_id": str(draft.id), "status": "submitted"}

    await _run(services, "advance_draft_status", user_id, input)

    assert await read_drafts(services, user_id) == [
        draft.evolve(status=_SUBMITTED, submitted_at=LATER, updated_at=LATER)
    ]


async def test_a_draft_from_start_to_answered(services: CommandServices) -> None:
    user_id = await register(services)
    decision = await _appealable(services, user_id)
    times = [NOW + timedelta(days=day) for day in range(8)]
    steps: list[tuple[str, dict[str, Any]]] = [
        ("update_draft_fields", {"fields": {"grounds": "TEST grounds"}}),
        ("advance_draft_status", {"status": "ready"}),
        # One more field after "ready": the draft is open again until the user marks it.
        ("update_draft_fields", {"fields": {"attachments": "TEST payslip"}}),
        ("advance_draft_status", {"status": "ready"}),
        ("advance_draft_status", {"status": "submitted"}),
        ("advance_draft_status", {"status": "awaiting"}),
        ("advance_draft_status", {"status": "answered"}),
    ]

    created = await _run(
        services,
        "create_draft",
        user_id,
        {"type": "appeal", "source_object": _decision_source(decision)},
    )
    draft_id = created.objects[0].id
    statuses = [created.objects[0].status]
    for when, (command, input) in zip(times[1:], steps, strict=True):
        services.clock.value = when  # type: ignore[attr-defined]
        result = await _run(services, command, user_id, {"draft_id": str(draft_id), **input})
        statuses.append(result.objects[0].status)

    expected = [
        "drafting",
        "drafting",
        "ready",
        "drafting",
        "ready",
        "submitted",
        "awaiting",
        "answered",
    ]
    assert statuses == expected
    expected_draft = Draft(
        id=draft_id,
        user_id=user_id,
        origin_event_id=created.event_id,
        created_at=times[0],
        updated_at=times[7],
        type=DraftType.APPEAL,
        language=Locale.FI,
        fields={"grounds": "TEST grounds", "attachments": "TEST payslip"},
        source_object=ObjectRef(type=ObjectType.DECISION, id=decision.id),
        submitted_at=times[5],
        reply_due=None,
        status=DraftStatus.ANSWERED,
    )
    assert await read_drafts(services, user_id) == [
        expected_draft.evolve(body=_body(expected_draft, decision))
    ]
    # Every step left exactly one event, all of them the user's.
    events = (await read_events(services, user_id))[1:]
    assert [e.command for e in events] == ["create_draft", *(command for command, _ in steps)]
    assert {(e.actor_kind, e.actor_id) for e in events} == {(ActorKind.USER, str(user_id))}
    assert [e.result[0].status for e in events] == expected


@pytest.mark.parametrize("before", [_DRAFTING, _READY, _SUBMITTED, _AWAITING])
async def test_an_agent_may_not_advance_a_draft(
    services: CommandServices, before: DraftStatus
) -> None:
    user_id = await register(services)
    draft = await seed_draft(services, user_id, before)
    following = list(DraftStatus)[list(DraftStatus).index(before) + 1]

    with pytest.raises(ActorNotPermittedError):
        await _run(
            services,
            "advance_draft_status",
            user_id,
            {"draft_id": str(draft.id), "status": following.value},
            actor=AGENT,
        )

    # Not even proposed: nothing reaches the inbox.
    assert await read_drafts(services, user_id) == [draft]
    assert await read_findings(services, user_id) == []
    assert await _commands(services, user_id) == ["register_user"]


# --- All three ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("command", "by"),
    [
        ("update_draft_fields", "user"),
        ("update_draft_fields", "agent"),
        ("advance_draft_status", "user"),
    ],
)
async def test_another_users_draft_is_not_found(
    services: CommandServices, command: str, by: str
) -> None:
    user_id = await register(services)
    other_id = await register(services)
    foreign = await seed_draft(services, other_id)

    with pytest.raises(ObjectNotFoundError):
        await _run(services, command, user_id, _on(command, foreign.id), actor=_actor(by, user_id))
    with pytest.raises(ObjectNotFoundError):
        await _run(services, command, user_id, _on(command, new_id()), actor=_actor(by, user_id))

    assert await read_drafts(services, other_id) == [foreign]
    assert await _commands(services, user_id) == ["register_user"]


@pytest.mark.parametrize(("command", "by"), CALLS)
async def test_writes_one_event_with_the_callers_actor(
    services: CommandServices, command: str, by: str
) -> None:
    user_id = await register(services)
    input = await _accepted(services, user_id, command)
    actor = _actor(by, user_id)

    result = await _run(services, command, user_id, input, actor=actor)

    events = await read_events(services, user_id)
    assert [e.command for e in events] == ["register_user", command]
    assert events[-1].id == result.event_id
    assert (events[-1].actor_kind, events[-1].actor_id) == (actor.kind, actor.id)


@pytest.mark.parametrize(("command", "by"), CALLS)
async def test_replay_returns_the_stored_result_without_a_new_event(
    services: CommandServices, command: str, by: str
) -> None:
    user_id = await register(services)
    input = await _accepted(services, user_id, command)
    actor = _actor(by, user_id)
    key = new_id()
    first = await _run(services, command, user_id, input, actor=actor, key=key)
    drafts = await read_drafts(services, user_id)
    services.clock.value = LATER  # type: ignore[attr-defined]

    again = await _run(services, command, user_id, input, actor=actor, key=key)

    assert again == first.evolve(replayed=True)
    assert await read_drafts(services, user_id) == drafts
    assert await _commands(services, user_id) == ["register_user", command]


@pytest.mark.parametrize("command", COMMANDS)
async def test_system_actor_is_refused(services: CommandServices, command: str) -> None:
    user_id = await register(services)
    input = await _accepted(services, user_id, command)
    drafts = await read_drafts(services, user_id)

    with pytest.raises(ActorNotPermittedError):
        await _run(services, command, user_id, input, actor=Actor.system("test_job"))

    assert await read_drafts(services, user_id) == drafts


@pytest.mark.parametrize(
    ("command", "change", "submitted"),
    [
        ("update_draft_fields", {"fields": {"own_words": "TEST text"}}, False),
        ("advance_draft_status", {"status": "submitted"}, True),
    ],
)
async def test_a_command_that_started_before_the_draft_was_written_still_applies(
    services: CommandServices, command: str, change: dict[str, Any], submitted: bool
) -> None:
    # A command takes its time before it waits for the user lock, so the draft it then finds
    # can be newer than the command itself.
    user_id = await register(services)
    draft = await seed_draft(services, user_id, DraftStatus.READY)
    services.clock.value = NOW - timedelta(seconds=1)  # type: ignore[attr-defined]

    await _run(services, command, user_id, {"draft_id": str(draft.id), **change})

    (stored,) = await read_drafts(services, user_id)
    assert stored.status is not draft.status
    # Timestamps never run backwards, and a draft isn't submitted before it was last written.
    assert stored.updated_at == draft.updated_at
    assert stored.submitted_at == (draft.updated_at if submitted else None)


_ID = str(new_id())


@pytest.mark.parametrize(
    ("command", "input"),
    [
        ("create_draft", {}),
        ("create_draft", {"type": "love_letter"}),
        ("create_draft", {"type": "data_request", "status": "ready"}),
        ("create_draft", {"type": "data_request", "fields": {"reason": "x"}}),
        ("create_draft", {"type": "data_request", "language": "de"}),
        ("create_draft", {"type": "data_request", "source_object": {"type": "decision"}}),
        ("create_draft", {"type": "data_request", "source_object": {"id": _ID}}),
        (
            "create_draft",
            {"type": "data_request", "source_object": {"type": "decision", "id": "not-a-uuid"}},
        ),
        (
            "create_draft",
            {"type": "data_request", "source_object": {"type": "decision", "id": _ID, "x": 1}},
        ),
        ("update_draft_fields", {}),
        ("update_draft_fields", {"draft_id": _ID}),
        ("update_draft_fields", {"fields": {"reason": "x"}}),
        ("update_draft_fields", {"draft_id": "not-a-uuid", "fields": {"reason": "x"}}),
        ("update_draft_fields", {"draft_id": _ID, "fields": [["reason", "x"]]}),
        ("update_draft_fields", {"draft_id": _ID, "fields": {"reason": "x"}, "status": "ready"}),
        ("advance_draft_status", {}),
        ("advance_draft_status", {"draft_id": _ID}),
        ("advance_draft_status", {"status": "ready"}),
        ("advance_draft_status", {"draft_id": _ID, "status": "sent"}),
        ("advance_draft_status", {"draft_id": _ID, "status": "discarded"}),
        ("advance_draft_status", {"draft_id": "not-a-uuid", "status": "ready"}),
        ("advance_draft_status", {"draft_id": _ID, "status": "submitted", "submitted_at": "x"}),
    ],
)
async def test_invalid_input(
    services: CommandServices, command: str, input: dict[str, Any]
) -> None:
    user_id = await register(services)
    with pytest.raises(InvalidInputError):
        await _run(services, command, user_id, input)
    assert await read_drafts(services, user_id) == []


# --- Raw rows -------------------------------------------------------------------------------


async def test_a_drafts_fields_are_stored_as_ciphertext(services: CommandServices) -> None:
    user_id = await register(services)
    created = await _run(services, "create_draft", user_id, {"type": "data_request"})
    draft_id = created.objects[0].id
    empty = await _raw_draft(services, draft_id)

    await _run(
        services,
        "update_draft_fields",
        user_id,
        {"draft_id": str(draft_id), "fields": {"own_words": SENTINEL}},
    )

    filled = await _raw_draft(services, draft_id)
    # Also with nothing filled in yet, and the field names are as hidden as the texts.
    for row in (empty, filled):
        for column in ("fields", "body"):
            assert isinstance(row[column], bytes), column
            assert len(row[column]) >= MIN_CIPHERTEXT_BYTES, column
            assert SENTINEL.encode() not in row[column], column
        assert b"own_words" not in row["fields"]
    assert empty["fields"] != filled["fields"]
    (stored,) = await read_drafts(services, user_id)
    assert stored.fields == {"own_words": SENTINEL}
    assert stored.body is not None and SENTINEL in stored.body


async def test_an_edit_keeps_the_drafts_text_as_ciphertext(services: CommandServices) -> None:
    user_id = await register(services)
    draft = await seed_draft(
        services, user_id, body=f"body {SENTINEL}", translation=f"translation {SENTINEL}"
    )

    await _run(
        services,
        "update_draft_fields",
        user_id,
        {"draft_id": str(draft.id), "fields": {"own_words": SENTINEL}},
    )

    row = await _raw_draft(services, draft.id)
    for column in ("fields", "body", "translation"):
        assert isinstance(row[column], bytes), column
        assert len(row[column]) >= MIN_CIPHERTEXT_BYTES, column
        assert SENTINEL.encode() not in row[column], column
    (stored,) = await read_drafts(services, user_id)
    # The edit renders the body again; the translation stays as it was.
    assert stored.body == _body(stored)
    assert stored.translation == draft.translation
    assert stored.fields == {"own_words": SENTINEL}
