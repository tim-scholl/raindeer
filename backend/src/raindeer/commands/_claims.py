"""Storing a verified answer's citations (ADR-0024, task 7.11).

The command that stores an explanation, a chat answer or a draft's text calls `store_citations`
in its own transaction, so the citations and the answer are written together. Each section
version a kept claim cites becomes a `verified` citation with the verifier's alias; its id goes
back into the claim, where the view finds it. Case and catalog citations stay in the claim
only: the table points into the corpus. Removed claims store nothing.
"""

from raindeer.commands._framework import CommandContext
from raindeer.db.repositories import CitationRepository
from raindeer.domain.claims import CitationRef, Claim, SectionCitation, VerifiedText
from raindeer.domain.ids import new_id
from raindeer.domain.models import Citation
from raindeer.domain.refs import ObjectRef
from raindeer.domain.statuses import CitationStatus
from raindeer.llm.aliases import Alias


async def store_citations(
    ctx: CommandContext, owner: ObjectRef, verified: VerifiedText, verifier_alias: Alias
) -> VerifiedText:
    """`verified` with every section citation's stored id set. Raises ValueError for a claim
    whose citations were stored already."""
    repository = CitationRepository(ctx.session, ctx.cipher)
    claims: list[Claim] = []
    for claim in verified.claims:
        # The claim as written, before its ids are set: what each of its citations supports.
        text = claim.model_dump_json()
        citations: list[CitationRef] = []
        for citation in claim.citations:
            if isinstance(citation, SectionCitation):
                if citation.citation_id is not None:
                    raise ValueError("the claim's citations are stored already")
                stored = Citation(
                    id=new_id(),
                    user_id=ctx.user_id,
                    origin_event_id=ctx.event_id,
                    created_at=ctx.now,
                    updated_at=ctx.now,
                    owner=owner,
                    section_version_id=citation.section_version_id,
                    claim=text,
                    verifier_alias=verifier_alias.value,
                    status=CitationStatus.VERIFIED,
                )
                await repository.add(stored)
                citation = citation.evolve(citation_id=stored.id)
            citations.append(citation)
        claims.append(claim.evolve(citations=tuple(citations)))
    return verified.evolve(claims=tuple(claims))
