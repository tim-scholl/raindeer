"""record_explanation: the explainer's outcome for one explanation (system only, ADR-0024).

From `preparing` only, once: `ready` with the four modes of kept claims, or `failed` with a
reason. A ready explanation's section citations are stored as `verified` with the verifier's
alias, owned by the explanation, in this transaction (`store_citations`); their ids go back into
the stored claims.
"""

from collections.abc import Sequence
from typing import Self
from uuid import UUID

from pydantic import model_validator

from raindeer.commands._case import lock_case_file, touched_at
from raindeer.commands._claims import store_citations
from raindeer.commands._explanations import explanation_ref
from raindeer.commands._framework import (
    CommandContext,
    CommandInput,
    InvalidInputError,
    command,
)
from raindeer.db.repositories import ExplanationRepository, NotFoundError
from raindeer.domain.actors import ActorKind
from raindeer.domain.claims import SectionCitation, VerifiedText
from raindeer.domain.explanations import ExplainedMode, ExplanationContent
from raindeer.domain.lifecycles import EXPLANATION_LIFECYCLE
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import ExplanationFailure, ExplanationStatus
from raindeer.llm.aliases import Alias

_NAME = "record_explanation"


class RecordExplanation(CommandInput):
    explanation_id: UUID
    # Ready: the kept claims, and the verifier that kept them.
    content: ExplanationContent | None = None
    verifier_alias: Alias | None = None
    # Failed: why.
    failure_reason: ExplanationFailure | None = None

    @model_validator(mode="after")
    def _content_or_reason(self) -> Self:
        ready = self.content is not None
        if ready == (self.failure_reason is not None):
            raise ValueError("give the content or a failure reason")
        if ready != (self.verifier_alias is not None):
            raise ValueError("the content comes with its verifier's alias, and only it")
        return self


@command(_NAME, input=RecordExplanation, actors={ActorKind.SYSTEM})
async def record_explanation(ctx: CommandContext, input: RecordExplanation) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    repository = ExplanationRepository(ctx.session, ctx.cipher)
    explanation = await repository.get_for_update(input.explanation_id)
    if explanation is None:
        raise NotFoundError(f"no explanation {input.explanation_id} for this user")
    # Checked before any citation is stored: an outcome is recorded once.
    failed = input.content is None or input.verifier_alias is None
    target = ExplanationStatus.FAILED if failed else ExplanationStatus.READY
    status = EXPLANATION_LIFECYCLE.transition(explanation.status, target)
    updated_at = touched_at(ctx, explanation)
    if input.content is None or input.verifier_alias is None:
        recorded = explanation.evolve(
            status=status, updated_at=updated_at, failure_reason=input.failure_reason
        )
    else:
        owner = ObjectRef(type=ObjectType.EXPLANATION, id=explanation.id)
        content = await _with_citations(ctx, owner, input.content, input.verifier_alias)
        recorded = explanation.evolve(
            status=status,
            updated_at=updated_at,
            content=content,
            removed_claims=content.removed_claims,
        )
    await repository.update(recorded)
    return [explanation_ref(recorded)]


async def _with_citations(
    ctx: CommandContext, owner: ObjectRef, content: ExplanationContent, alias: Alias
) -> ExplanationContent:
    """`content` with every section citation stored and its id set, claims in the same order."""
    shown = list(content.claims())
    if any(
        isinstance(c, SectionCitation) and c.citation_id is not None
        for s in shown
        for c in s.claim.citations
    ):
        raise InvalidInputError(_NAME, [{"loc": ["content"], "type": "citations_stored"}])
    stored = await store_citations(
        ctx, owner, VerifiedText(claims=tuple(s.claim for s in shown)), alias
    )
    claims = iter(s.evolve(claim=claim) for s, claim in zip(shown, stored.claims, strict=True))
    headline = next(claims)

    def mode(written: ExplainedMode) -> ExplainedMode:
        return written.evolve(claims=tuple(next(claims) for _ in written.claims))

    # The modes in `claims()` order: plain language, easy language, legal detail.
    return content.evolve(
        headline=headline,
        plain_language=mode(content.plain_language),
        easy_language=mode(content.easy_language),
        legal_detail=mode(content.legal_detail),
    )
