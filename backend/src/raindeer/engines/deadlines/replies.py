"""Reply dates for submitted drafts (ADR-0018, task 4.11).

The authority's period runs from the day it received the draft; the engine counts from the day
the user says they sent it. Sent electronically that is the same day; by post the date comes out
early, never late. No reminder for a reply date in phase 4.
"""

from datetime import date

from raindeer.domain.drafts import DraftType
from raindeer.engines.deadlines.calendar import add_months, next_business_day
from raindeer.engines.deadlines.rules import reply_rule


def reply_due(draft_type: DraftType, submitted_on: date) -> date | None:
    """The day a reply to a draft of `draft_type` submitted on `submitted_on` (Helsinki) is due,
    or None when the table has no period for the type: the same day of the month after (1182/71
    art. 3(2)(c)), rolled forward from a day a deadline can't end on (art. 3(4))."""
    rule = reply_rule(draft_type)
    if rule is None:
        return None
    return next_business_day(add_months(submitted_on, rule.months))
