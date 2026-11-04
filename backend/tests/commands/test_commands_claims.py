"""Storing a verified answer's citations (ADR-0024, task 7.11), through a fake command as the
explanation, chat answer and draft commands will call it: one `verified` citation per cited
section version with the verifier's alias, its id back in the claim, the claim ciphertext."""

import dataclasses
from collections.abc import Sequence

import pytest
from command_support import register, user_key
from sqlalchemy import select

from corpus_support import seed_section_version
from raindeer.commands._claims import store_citations
from raindeer.commands._framework import (
    Actor,
    CommandContext,
    CommandInput,
    CommandServices,
    Registry,
    dispatch,
)
from raindeer.db.models import CitationRow
from raindeer.db.repositories import CitationRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.claims import (
    CatalogCitation,
    Claim,
    ClaimKind,
    ObjectCitation,
    SectionCitation,
    TextRun,
    ValueSlot,
    VerifiedText,
)
from raindeer.domain.ids import new_id
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import CitationStatus
from raindeer.llm.aliases import Alias
from raindeer.security.crypto import FieldCipher

SENTINEL = "SENTINEL-claims-qxbz"
answers = Registry()
STORED: list[VerifiedText] = []


class StoreAnswer(CommandInput):
    owner: ObjectRef
    verified: VerifiedText


@answers.command("store_answer", input=StoreAnswer, actors={ActorKind.SYSTEM})
async def store_answer(ctx: CommandContext, input: StoreAnswer) -> Sequence[ResultRef]:
    stored = await store_citations(ctx, input.owner, input.verified, Alias.VERIFY)
    STORED.append(stored)
    return [
        ResultRef(type=ObjectType.CITATION, id=c.citation_id, status="verified")
        for claim in stored.claims
        for c in claim.citations
        if isinstance(c, SectionCitation) and c.citation_id is not None
    ]


@pytest.fixture
def answer_services(services: CommandServices) -> CommandServices:
    """The fake command's registry; users are registered through the real one."""
    STORED.clear()
    return dataclasses.replace(services, registry=answers)


async def test_each_cited_section_version_is_stored_as_verified(
    services: CommandServices, answer_services: CommandServices
) -> None:
    user_id = await register(services)
    async with answer_services.session_factory() as session, session.begin():
        first = await seed_section_version(session, key="34")
        second = await seed_section_version(session, key="35")
    owner = ObjectRef(type=ObjectType.CHAT_MESSAGE, id=new_id())
    decision = ObjectRef(type=ObjectType.DECISION, id=new_id())
    legal = Claim(
        kind=ClaimKind.LEGAL,
        parts=(TextRun(text=f"TEST {SENTINEL} valitus."),),
        citations=(
            SectionCitation(section_version_id=first.id),
            SectionCitation(section_version_id=second.id),
        ),
    )
    case = Claim(
        kind=ClaimKind.CASE,
        parts=(TextRun(text="TEST tuki "), ValueSlot(slot="decision.amount", ref=decision.id)),
        citations=(ObjectCitation(object=decision),),
    )
    catalog = Claim(
        kind=ClaimKind.CATALOG,
        parts=(TextRun(text="TEST oikeusapu."),),
        citations=(CatalogCitation(entry="referral.legal_aid"),),
    )
    verified = VerifiedText(claims=(legal, case, catalog), removed_claims=2)

    result = await dispatch(
        answer_services,
        "store_answer",
        StoreAnswer(owner=owner, verified=verified),
        actor=Actor.system("test_job"),
        user_id=user_id,
        idempotency_key=new_id(),
    )

    (stored,) = STORED
    assert stored.removed_claims == 2
    # Only section versions are rows; the other citations stay as they were.
    assert stored.claims[1:] == (case, catalog)
    ids = [c.citation_id for c in stored.claims[0].citations if isinstance(c, SectionCitation)]
    assert [ref.id for ref in result.objects] == ids
    async with answer_services.session_factory() as session:
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        rows = await CitationRepository(session, cipher).list()
        raw = (await session.execute(select(CitationRow.claim))).scalars().all()
    by_id = {row.id: row for row in rows}
    assert set(by_id) == set(ids)
    for citation, version in zip(ids, (first, second), strict=True):
        assert citation is not None
        row = by_id[citation]
        assert (row.owner, row.section_version_id) == (owner, version.id)
        assert (row.status, row.verifier_alias) == (CitationStatus.VERIFIED, "raindeer-verify")
        assert row.verified
        # The claim as written, before its ids were set.
        assert Claim.model_validate_json(row.claim) == legal
    assert raw and all(SENTINEL.encode() not in value for value in raw)


async def test_citations_stored_already_are_refused(
    services: CommandServices, answer_services: CommandServices
) -> None:
    user_id = await register(services)
    claim = Claim(
        kind=ClaimKind.LEGAL,
        parts=(TextRun(text="TEST."),),
        citations=(SectionCitation(section_version_id=new_id(), citation_id=new_id()),),
    )

    with pytest.raises(ValueError, match="stored already"):
        await dispatch(
            answer_services,
            "store_answer",
            StoreAnswer(
                owner=ObjectRef(type=ObjectType.DRAFT, id=new_id()),
                verified=VerifiedText(claims=(claim,)),
            ),
            actor=Actor.system("test_job"),
            user_id=user_id,
            idempotency_key=new_id(),
        )
