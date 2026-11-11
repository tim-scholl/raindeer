"""Each seeded persona's assessment on its seeding month against the suite's expectation."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from raindeer.domain.statuses import BenefitStatus
from raindeer.domain.values import Money
from raindeer.engines.rules.assess import Assessment, Reproduction
from raindeer.evals.rules.personas import PersonaCaseFile
from raindeer.evals.rules.suite import ExpectedPersona


def euros(amount: Money | Decimal | None) -> str | None:
    """'412.00', '-1.01'; None stays None."""
    if amount is None:
        return None
    if isinstance(amount, Decimal):
        return f"{amount:.2f}"
    sign = "-" if amount.cents < 0 else ""
    whole, cents = divmod(abs(amount.cents), 100)
    return f"{sign}{whole}.{cents:02d}"


@dataclass(frozen=True)
class PersonaRun:
    name: str
    assessment: Assessment
    # What doesn't match the expectation, one line each; empty when it all does.
    problems: tuple[str, ...]

    @property
    def passed(self) -> bool:
        return not self.problems

    @property
    def calculation_differs(self) -> tuple[Reproduction, ...]:
        return differing(self.assessment)


def differing(assessment: Assessment) -> tuple[Reproduction, ...]:
    """The rows `recompute_benefits` raises a `calculation_differs` finding for, by month."""
    return tuple(sorted(assessment.differing(), key=lambda r: (r.month, r.benefit.value)))


def check_persona(name: str, expected: ExpectedPersona) -> PersonaRun:
    assessment = PersonaCaseFile(name).assess()
    problems: list[str] = []
    computed = {item.benefit: item for item in assessment.benefits}
    for code in sorted(set(computed) | set(expected.benefits)):
        want, got = expected.benefits.get(code), computed.get(code)
        if want is None or got is None:
            problems.append(f"{code.value}: {'not expected' if want is None else 'not computed'}")
            continue
        if (want.status, euros(want.amount)) != (got.status, euros(got.amount)):
            problems.append(
                f"{code.value}: expected {_shown(want.status, euros(want.amount))}, "
                f"computed {_shown(got.status, euros(got.amount))}"
            )
    wanted = sorted(
        (d.benefit.value, d.month, euros(d.decision_amount), euros(d.calculated_amount))
        for d in expected.calculation_differs
    )
    found = sorted(
        (r.benefit.value, r.month, euros(r.decision_amount), euros(r.calculated_amount))
        for r in differing(assessment)
    )
    if wanted != found:
        problems.append(f"calculation_differs: expected {_rows(wanted)}, computed {_rows(found)}")
    return PersonaRun(name=name, assessment=assessment, problems=tuple(problems))


def _shown(status: BenefitStatus, amount: str | None) -> str:
    return status.value if amount is None else f"{status.value} {amount}"


def _rows(rows: Sequence[tuple[str, object, str | None, str | None]]) -> str:
    if not rows:
        return "none"
    return "; ".join(f"{b} {m}: {d} against {c}" for b, m, d, c in rows)
