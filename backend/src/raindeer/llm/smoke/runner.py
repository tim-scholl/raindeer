"""Run smoke cases: each alias and check through its own client, so each has its own cassette.

Outcomes: pass; fail (a wrong answer); error (a model call error, with its class, kept apart
from wrong answers); skip (an alias not checked, with the reason). A `CassetteMissError` is not
an outcome: it propagates, so a test fails with the re-record hint.
"""

import time
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from typing import Literal

import structlog

from raindeer.llm.aliases import Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.errors import LlmError, ModelRequestError, ModelUnavailableError
from raindeer.llm.smoke.checks import CHECKS, Calls, CaseContext
from raindeer.llm.smoke.suite import AliasSuite, Check, Level, Suite

logger = structlog.get_logger(__name__)

type Outcome = Literal["pass", "fail", "skip", "error"]
# A fresh client per case, closed after it.
type ClientFactory = Callable[[AliasSuite, Check], LlmClient]


@dataclass(frozen=True)
class CaseResult:
    alias: Alias
    # None for a skipped alias's single row.
    check: Check | None
    level: Level | None
    outcome: Outcome
    reason: str
    latency_seconds: float
    attempts: int
    # Requests beyond those the case meant to send (transport retries).
    retries: int
    error_class: str | None
    # The model the gateway reported (the gateway may report the alias itself).
    model: str | None
    # The model's answer: always for the Finnish check, otherwise only when a check failed.
    output: str | None = field(repr=False)


async def run_case(
    suite: Suite, entry: AliasSuite, check: Check, level: Level, make_client: ClientFactory
) -> CaseResult:
    calls = Calls()
    started = time.perf_counter()
    try:
        async with make_client(entry, check) as client:
            verdict = await CHECKS[check](CaseContext(client, suite, entry, check, calls))
    except LlmError as error:
        failed = (
            error.attempts if isinstance(error, ModelUnavailableError | ModelRequestError) else 0
        )
        attempts = calls.attempts + failed
        return CaseResult(
            alias=entry.alias,
            check=check,
            level=level,
            outcome="error",
            # The error's message holds the alias, status and reason only (ADR-0013).
            reason=str(error),
            latency_seconds=time.perf_counter() - started,
            attempts=attempts,
            retries=max(attempts - calls.count - 1, 0),
            error_class=type(error).__name__,
            model=calls.model,
            output=None,
        )
    return CaseResult(
        alias=entry.alias,
        check=check,
        level=level,
        outcome="pass" if verdict.passed else "fail",
        reason=verdict.reason,
        latency_seconds=time.perf_counter() - started,
        attempts=calls.attempts,
        retries=max(calls.attempts - calls.count, 0),
        error_class=None,
        model=calls.model,
        output=verdict.output,
    )


async def run_suite(
    suite: Suite,
    make_client: ClientFactory,
    *,
    aliases: Collection[Alias] | None = None,
    on_result: Callable[[CaseResult], None] | None = None,
) -> list[CaseResult]:
    """Every case of the selected aliases (all by default), one after another.

    Sequential on purpose: the aliases sharing one model run back to back, and parallel calls
    to different local models compete for the same GPU (task 2.1 Notes).
    """
    results: list[CaseResult] = []

    def add(result: CaseResult) -> None:
        results.append(result)
        if on_result is not None:
            on_result(result)

    for alias, entry in suite.aliases.items():
        if aliases is not None and alias not in aliases:
            continue
        if entry.skip is not None:
            add(_skipped(entry, entry.skip))
            continue
        for check, level in entry.cases():
            logger.info("smoke.case", role=entry.role, check=check.value)
            add(await run_case(suite, entry, check, level, make_client))
    return results


def exit_code(results: Collection[CaseResult]) -> int:
    """1 when a required check failed or errored, else 0; informational ones don't count."""
    return int(any(r.level == "required" and r.outcome in ("fail", "error") for r in results))


def _skipped(entry: AliasSuite, reason: str) -> CaseResult:
    return CaseResult(
        alias=entry.alias,
        check=None,
        level=None,
        outcome="skip",
        reason=reason,
        latency_seconds=0.0,
        attempts=0,
        retries=0,
        error_class=None,
        model=None,
        output=None,
    )
