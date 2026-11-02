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

from raindeer.domain.kinds import Locale
from raindeer.queries._claims import ClaimsView, ClaimView
from raindeer.queries._view import ViewModel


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
