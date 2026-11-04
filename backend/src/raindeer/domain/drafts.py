"""Draft type codes v1, field kinds and the limits the catalog specs work within
(docs/catalog/drafts/, ADR-0025)."""

from enum import StrEnum
from typing import Final

from raindeer.domain.kinds import Locale


class DraftType(StrEnum):
    RECONSIDERATION_REQUEST = "reconsideration_request"
    # Valitus: to the appeals board, sent to Kela (ADR-0025).
    APPEAL = "appeal"
    CHANGE_REPORT = "change_report"
    # GDPR Art. 15 request for one's own data.
    DATA_REQUEST = "data_request"
    BENEFIT_APPLICATION_PREPARATION = "benefit_application_preparation"
    DECISION_GROUNDS_REQUEST = "decision_grounds_request"
    INFORMATION_REQUEST_REPLY = "information_request_reply"


class DraftFieldKind(StrEnum):
    """Who writes a draft field (ADR-0025)."""

    # The user writes it; never checked for numbers, never sent to a model unredacted.
    USER_TEXT = "user_text"
    # A code from the spec's list.
    CHOICE = "choice"
    # The drafter writes it as verified claims; once the user edits it, it is the user's text.
    DRAFTED = "drafted"
    # A value the system resolves from the source object.
    SLOT = "slot"


# The slots a draft's `slot` field may name, all read from the source decision; task 7.11's
# resolver covers them.
DRAFT_SLOTS: Final = frozenset({"decision.decision_date"})

# The languages a letter is written in: the official languages its spec's templates use.
LETTER_LOCALES: Final = frozenset({Locale.FI, Locale.SV})

# Characters of field text per draft, across all its fields (owner, 2026-11-02).
DRAFT_TEXT_LIMIT: Final = 20_000
