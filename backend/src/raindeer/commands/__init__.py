"""Every write to the case file: one module per command with schema, handler and permissions.

Importing this package registers every command in `registry` (ADR-0008): add one import per
new command module here.
"""

from raindeer.commands import (
    answer_onboarding,
    confirm_fact,
    correct_fact,
    dismiss_fact,
    register_user,
    update_preferences,
)
from raindeer.commands._framework import registry

__all__ = [
    "answer_onboarding",
    "confirm_fact",
    "correct_fact",
    "dismiss_fact",
    "register_user",
    "registry",
    "update_preferences",
]
