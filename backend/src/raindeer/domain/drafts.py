"""Draft type codes v1 and field kinds. Field specs arrive with the catalog in phase 7
(docs/catalog/drafts/)."""

from enum import StrEnum


class DraftType(StrEnum):
    RECONSIDERATION_REQUEST = "reconsideration_request"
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
