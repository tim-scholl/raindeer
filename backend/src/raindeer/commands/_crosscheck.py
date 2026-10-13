"""What the commands that change confirmed income or active decisions share: they ask for the
income cross-check once they have committed (ADR-0016). The worker job runs `record_crosscheck`.
"""

from raindeer.commands._framework import CommandContext
from raindeer.engines.crosscheck import INCOME_KEYS

CROSSCHECK_TASK = "raindeer.worker.crosscheck"
# The system actor's name on the job's events.
CROSSCHECK_JOB = "crosscheck"


def request_crosscheck(ctx: CommandContext) -> None:
    """Queue the user's cross-check after commit; one waiting job per user is enough, as each
    run reads everything confirmed by then."""
    user_id = str(ctx.user_id)
    ctx.defer_after_commit(
        CROSSCHECK_TASK, {"user_id": user_id}, lock=f"{CROSSCHECK_TASK}:{user_id}"
    )


def is_income_key(key: str) -> bool:
    return key in INCOME_KEYS
