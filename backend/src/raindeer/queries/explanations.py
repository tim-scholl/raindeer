"""GET /v1/decisions/{id}/explanation: the newest explanation of a decision in a locale
(ADR-0024).

An explanation is produced on request (`request_explanation`) by a worker job and stored per
decision, locale and prompt version. `none` means nothing was requested yet for this decision
version and prompt version; `failed` may be requested again. The view model is published in task
7.1; the read lands in task 7.12.
"""

from datetime import date
from enum import StrEnum
from uuid import UUID

from pydantic import AwareDatetime

from raindeer.commands._explanations import PROMPT_VERSION
from raindeer.db.repositories import DecisionRepository, ExplanationRepository
from raindeer.domain.kinds import Locale
from raindeer.queries._claims import ClaimsView, ClaimView, ClaimViews
from raindeer.queries._view import ViewContext, ViewModel, ViewNotFoundError


class ExplanationState(StrEnum):
    NONE = "none"
    PREPARING = "preparing"
    READY = "ready"
    # The headline failed or the run broke: the user sees the decision without an explanation.
    FAILED = "failed"


class ExplanationModes(ViewModel):
    """The four modes of the decision view (prototype `Decision.dc.html`)."""

    headline: ClaimView
    plain_language: ClaimsView
    # Selkokieli in Finnish, lättläst svenska in Swedish, plain English in English.
    easy_language: ClaimsView
    legal_detail: ClaimsView


class ExplanationView(ViewModel):
    decision_id: UUID
    locale: Locale
    status: ExplanationState
    # Set from `preparing` on.
    explanation_id: UUID | None
    # The date the cited sections are served on: the start of the decision's period, or its
    # decision date without one.
    as_of: date | None
    # Only when `ready`.
    modes: ExplanationModes | None
    # Legal basis strings of the decision that matched no section in force on `as_of`; the
    # explanation says so instead of citing them.
    unresolved_legal_basis: list[str]
    updated_at: AwareDatetime | None


async def load_explanation(ctx: ViewContext, decision_id: UUID, locale: Locale) -> ExplanationView:
    """The decision's newest explanation in `locale` under the current prompt version. Raises
    ViewNotFoundError for a decision that isn't the user's."""
    if await ctx.repo(DecisionRepository).get(decision_id) is None:
        raise ViewNotFoundError(f"no decision {decision_id}")
    found = await ctx.repo(ExplanationRepository).newest(decision_id, locale, PROMPT_VERSION)
    if found is None:
        return ExplanationView(
            decision_id=decision_id,
            locale=locale,
            status=ExplanationState.NONE,
            explanation_id=None,
            as_of=None,
            modes=None,
            unresolved_legal_basis=[],
            updated_at=None,
        )
    content = found.content
    modes = None
    if content is not None:
        views = await ClaimViews.load(ctx.session, content.claims(), found.as_of)
        modes = ExplanationModes(
            headline=views.claim(content.headline),
            plain_language=views.claims(
                content.plain_language.claims, content.plain_language.removed_claims
            ),
            easy_language=views.claims(
                content.easy_language.claims, content.easy_language.removed_claims
            ),
            legal_detail=views.claims(
                content.legal_detail.claims, content.legal_detail.removed_claims
            ),
        )
    return ExplanationView(
        decision_id=decision_id,
        locale=locale,
        status=ExplanationState(found.status.value),
        explanation_id=found.id,
        as_of=found.as_of,
        modes=modes,
        unresolved_legal_basis=[] if content is None else list(content.unresolved_legal_basis),
        updated_at=found.updated_at,
    )
