"""Plaintext kind and code enums used by the object models.

Display text for every member lives in the frontend's i18n files (fi, sv, en).
"""

from enum import StrEnum


class Locale(StrEnum):
    FI = "fi"
    SV = "sv"
    EN = "en"


class BenefitCode(StrEnum):
    """Benefits covered by the MVP; decisions about anything else use OTHER."""

    YLEISTUKI = "yleistuki"
    HOUSING_ALLOWANCE = "housing_allowance"
    TOIMEENTULOTUKI = "toimeentulotuki"
    OTHER = "other"


class DocumentType(StrEnum):
    """Documents v1 from the concept; UNCLASSIFIED until intake has classified the file."""

    UNCLASSIFIED = "unclassified"
    KELA_DECISION = "kela_decision"
    INCOMES_REGISTER_EXTRACT = "incomes_register_extract"
    PAYSLIP = "payslip"
    RENTAL_AGREEMENT = "rental_agreement"
    EMPLOYMENT_SERVICES_LETTER = "employment_services_letter"
    INVOICE = "invoice"
    RECEIPT = "receipt"


class ParsePath(StrEnum):
    """How an extraction got the document's content (ADR-0016)."""

    TEXT_LAYER = "text_layer"
    OCR_HOSTED = "ocr_hosted"
    OCR_VISION = "ocr_vision"
    VISION = "vision"


class DecisionField(StrEnum):
    """Decision fields a user can correct in a document review (ADR-0016)."""

    AUTHORITY = "authority"
    BENEFIT = "benefit"
    DECISION_DATE = "decision_date"
    SENT_DATE = "sent_date"
    DELIVERY_METHOD = "delivery_method"
    PERIOD = "period"
    AMOUNT = "amount"
    INCOME_BASIS_MONTHLY = "income_basis_monthly"
    LEGAL_BASIS = "legal_basis"
    APPEAL = "appeal"


class ReceivedVia(StrEnum):
    UPLOAD = "upload"
    EMAIL = "email"


class Authority(StrEnum):
    KELA = "kela"
    EMPLOYMENT_SERVICES = "employment_services"
    OTHER = "other"


class DeliveryMethod(StrEnum):
    """How a decision reached the user; the deadline engine needs it for service dates."""

    POST = "post"
    ELECTRONIC = "electronic"
    IN_PERSON = "in_person"


class AppealType(StrEnum):
    RECONSIDERATION = "reconsideration"
    APPEAL = "appeal"


class DeadlineKind(StrEnum):
    RECONSIDERATION_REQUEST = "reconsideration_request"
    APPEAL = "appeal"  # valitus (ADR-0018)
    INFORMATION_REPLY = "information_reply"
    CHANGE_REPORT = "change_report"
    OTHER = "other"


class DeadlineAssumption(StrEnum):
    """What the deadline engine assumed for a missing or conflicting input (ADR-0018); a
    deadline with any assumption is an estimate."""

    SENT_DATE_FROM_DECISION_DATE = "sent_date_from_decision_date"
    SHORTEST_DELIVERY = "shortest_delivery"
    LETTER_PERIOD_DIFFERS = "letter_period_differs"
    LETTER_PERIOD_ONLY = "letter_period_only"


class ObligationKind(StrEnum):
    JOB_APPLICATIONS = "job_applications"
    INCOME_REPORTING = "income_reporting"
    OTHER = "other"


class ScenarioType(StrEnum):
    """Scenario types v1 from the concept."""

    TAKE_JOB = "take_job"
    JOB_ENDS = "job_ends"
    MOVE_OR_RENT_CHANGE = "move_or_rent_change"
    HOUSEHOLD_CHANGE = "household_change"


class NotificationChannel(StrEnum):
    IN_APP = "in_app"
    PUSH = "push"
    SMS = "sms"
    EMAIL = "email"


class ChatRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"
