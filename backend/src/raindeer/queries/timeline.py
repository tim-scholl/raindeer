"""GET /v1/timeline: deadlines, obligations and draft reply dates, by date.

Deadlines in every status but dismissed; a proposed one offers track and dismiss on itself, also
when its inbox card was dismissed (task 1.7). Active obligations with a next date. Drafts with a
reply date, in any status. Decisions and payments are not on it yet.
"""

from datetime import date

from raindeer.db.repositories import DraftRepository, ObligationRepository
from raindeer.domain.statuses import ObligationStatus
from raindeer.queries._items import (
    DeadlineEntry,
    DraftReplyEntry,
    ObligationEntry,
    TimelineEntry,
    deadline_entry,
    draft_reply_entry,
    entry_order,
    obligation_entry,
    shown_deadlines,
)
from raindeer.queries._view import ViewContext, ViewModel


class TimelineView(ViewModel):
    # Today in Helsinki, which every `days_remaining` counts from.
    today: date
    entries: list[TimelineEntry]


async def timeline_entries(
    ctx: ViewContext,
) -> list[DeadlineEntry | ObligationEntry | DraftReplyEntry]:
    """Every entry, sorted by date, then deadlines before obligations before replies."""
    entries: list[DeadlineEntry | ObligationEntry | DraftReplyEntry] = [
        deadline_entry(ctx, deadline) for deadline in await shown_deadlines(ctx)
    ]
    for obligation in await ctx.repo(ObligationRepository).list(status=ObligationStatus.ACTIVE):
        if obligation.next_due is not None:
            entries.append(obligation_entry(ctx, obligation, obligation.next_due))
    for draft in await ctx.repo(DraftRepository).list():
        if draft.reply_due is not None:
            entries.append(draft_reply_entry(ctx, draft, draft.reply_due))
    return sorted(entries, key=entry_order)


async def load_timeline(ctx: ViewContext) -> TimelineView:
    return TimelineView(today=ctx.today, entries=await timeline_entries(ctx))
