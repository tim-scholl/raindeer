"""Status enums for every case-file object.

Statuses for documents, facts, deadlines, findings, scenarios and drafts come from the
implementation plan's data model; benefit statuses from the concept's object model. The rest
are the smallest set the objects need (task 1.1 notes).
"""

from enum import StrEnum


class UserStatus(StrEnum):
    ACTIVE = "active"
    DELETED = "deleted"  # tombstone after delete_account (ADR-0009)


class DocumentStatus(StrEnum):
    RECEIVED = "received"
    PARSING = "parsing"
    EXTRACTED = "extracted"
    REVIEWED = "reviewed"
    FAILED = "failed"


class DocumentFailureReason(StrEnum):
    """Why intake gave up on a document (ADR-0015); set exactly when it is `failed`."""

    UNREADABLE = "unreadable"
    NOT_RECOGNIZED = "not_recognized"
    UNSUPPORTED_TYPE = "unsupported_type"
    EXTRACTION_FAILED = "extraction_failed"
    MODELS_UNAVAILABLE = "models_unavailable"


class ExtractionStatus(StrEnum):
    RECORDED = "recorded"


class FactStatus(StrEnum):
    PROPOSED = "proposed"
    CONFIRMED = "confirmed"
    DISMISSED = "dismissed"
    SUPERSEDED = "superseded"


class DecisionStatus(StrEnum):
    PROPOSED = "proposed"  # read from a document, not yet reviewed (ADR-0016)
    ACTIVE = "active"
    DISMISSED = "dismissed"
    SUPERSEDED = "superseded"  # a later decision replaced it


class BenefitStatus(StrEnum):
    PAID = "paid"
    CHANGED = "changed"
    MAYBE_ELIGIBLE = "maybe_eligible"
    ENDED = "ended"
    NOT_RELEVANT = "not_relevant"


class DeadlineStatus(StrEnum):
    PROPOSED = "proposed"
    TRACKED = "tracked"
    DISMISSED = "dismissed"
    DONE = "done"
    MISSED = "missed"


class ObligationStatus(StrEnum):
    ACTIVE = "active"
    ENDED = "ended"


class FindingStatus(StrEnum):
    NEW = "new"
    ACCEPTED = "accepted"
    DISMISSED = "dismissed"


class ScenarioStatus(StrEnum):
    SAVED = "saved"
    CONFIRMED = "confirmed"


class DraftStatus(StrEnum):
    DRAFTING = "drafting"
    READY = "ready"
    SUBMITTED = "submitted"
    AWAITING = "awaiting"
    ANSWERED = "answered"
    DISCARDED = "discarded"  # discard_draft: no longer needed, never sent (ADR-0025)


class CitationStatus(StrEnum):
    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    REJECTED = "rejected"


class NotificationStatus(StrEnum):
    SCHEDULED = "scheduled"
    SENT = "sent"
    CANCELLED = "cancelled"


class ChatMessageStatus(StrEnum):
    COMPLETE = "complete"
    FAILED = "failed"  # a streamed reply that ended with an error


class ExplanationStatus(StrEnum):
    PREPARING = "preparing"  # requested; the explainer job runs (ADR-0024)
    READY = "ready"
    FAILED = "failed"  # the headline failed or the run broke; it may be requested again


class ExplanationFailure(StrEnum):
    """Why an explanation is `failed`; set exactly then (task 7.12)."""

    # The verifier removed the headline (ADR-0024).
    HEADLINE_REMOVED = "headline_removed"
    # The explain model's answer failed validation twice.
    INVALID_ANSWER = "invalid_answer"
    # The models stayed unavailable, or the gateway refused the request, through the retries.
    MODELS_UNAVAILABLE = "models_unavailable"
    # Anything else on the job's last attempt.
    EXPLAINER_FAILED = "explainer_failed"


class DraftTextStatus(StrEnum):
    """The drafter's run for a draft (ADR-0025 amendment 2026-11-02): a worker job, so the draft
    says when it is still writing. Not the draft's own status: the user moves that."""

    # Never requested.
    NONE = "none"
    PREPARING = "preparing"
    READY = "ready"
    # The run broke or a drafted field kept no claim; it may be requested again.
    FAILED = "failed"


class DraftTextFailure(StrEnum):
    """Why a draft's text is `failed`; set exactly then (task 7.14)."""

    # The verifier removed every claim of a required drafted field.
    FIELD_REMOVED = "field_removed"
    # The draft model's answer failed validation twice.
    INVALID_ANSWER = "invalid_answer"
    # The models stayed unavailable, or the gateway refused the request, through the retries.
    MODELS_UNAVAILABLE = "models_unavailable"
    # The draft was submitted or discarded before the text was stored; its fields stay.
    DRAFT_CLOSED = "draft_closed"
    # Anything else on the job's last attempt.
    DRAFTER_FAILED = "drafter_failed"
