"""Every write to the case file: one module per command with schema, handler and permissions.

Importing this package registers every command in `registry` (ADR-0008): add one import per
new command module here.
"""

from raindeer.commands import (
    accept_finding,
    advance_draft_status,
    answer_onboarding,
    complete_deadline,
    confirm_fact,
    correct_fact,
    create_draft,
    delete_account,
    dismiss_deadline,
    dismiss_fact,
    dismiss_finding,
    export_case_file,
    record_crosscheck,
    register_document,
    register_user,
    review_document,
    track_deadline,
    update_draft_fields,
    update_preferences,
)
from raindeer.commands._framework import registry

__all__ = [
    "accept_finding",
    "advance_draft_status",
    "answer_onboarding",
    "complete_deadline",
    "confirm_fact",
    "correct_fact",
    "create_draft",
    "delete_account",
    "dismiss_deadline",
    "dismiss_fact",
    "dismiss_finding",
    "export_case_file",
    "record_crosscheck",
    "register_document",
    "register_user",
    "registry",
    "review_document",
    "track_deadline",
    "update_draft_fields",
    "update_preferences",
]
