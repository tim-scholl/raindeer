"""Draft type codes v1. Field specs arrive with the catalog in phase 7 (docs/catalog/drafts/)."""

from enum import StrEnum


class DraftType(StrEnum):
    RECONSIDERATION_REQUEST = "reconsideration_request"
    CHANGE_REPORT = "change_report"
    # GDPR Art. 15 request for one's own data.
    DATA_REQUEST = "data_request"
    BENEFIT_APPLICATION_PREPARATION = "benefit_application_preparation"
    DECISION_GROUNDS_REQUEST = "decision_grounds_request"
    INFORMATION_REQUEST_REPLY = "information_request_reply"
