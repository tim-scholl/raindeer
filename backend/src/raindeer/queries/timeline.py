"""GET /v1/timeline: deadlines, obligations and draft reply dates, by date; and past events.

Deadlines in every status but dismissed; a proposed one offers track and dismiss on itself, also
when its inbox card was dismissed (task 1.7). Active obligations with a next date. Drafts with a
reply date, in any status. Events (task 10.7): active and superseded decisions on their reviewed
decision date, and every received document on its Helsinki date. Payments are not on it yet.
"""

from datetime import date

from raindeer.db.repositories import DraftRepository, ObligationRepository
from raindeer.domain.statuses import ObligationStatus
from raindeer.queries._items import (
    DeadlineEntry,
    DraftReplyEntry,
    ObligationEntry,
    TimelineEntry,
    TimelineEvent,
    deadline_entries,
    draft_reply_entry,
    entry_order,
    next_reminders,
    obligation_entry,
    shown_deadlines,
    timeline_events,
)
from raindeer.queries._view import ViewContext, ViewModel


class TimelineView(ViewModel):
    # Today in Helsinki, which every `days_remaining` counts from.
    today: date
    entries: list[TimelineEntry]
    # Decisions and received documents; Now doesn't show them, the agents aren't shown them.
    events: list[TimelineEvent]


async def timeline_entries(
    ctx: ViewContext,
) -> list[DeadlineEntry | ObligationEntry | DraftReplyEntry]:
    """Every entry, sorted by date, then deadlines before obligations before replies."""
    reminders = await next_reminders(ctx)
    entries: list[DeadlineEntry | ObligationEntry | DraftReplyEntry] = [
        *await deadline_entries(ctx, await shown_deadlines(ctx), reminders)
    ]
    for obligation in await ctx.repo(ObligationRepository).list(status=ObligationStatus.ACTIVE):
        if obligation.next_due is not None:
            entries.append(obligation_entry(ctx, obligation, obligation.next_due, reminders))
    for draft in await ctx.repo(DraftRepository).list():
        if draft.reply_due is not None:
            entries.append(draft_reply_entry(ctx, draft, draft.reply_due))
    return sorted(entries, key=entry_order)


async def load_timeline(ctx: ViewContext) -> TimelineView:
    return TimelineView(
        today=ctx.today, entries=await timeline_entries(ctx), events=await timeline_events(ctx)
    )
