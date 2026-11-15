"""The What if eval's cases, `evals/golden/what_if/questions.yaml` (task 11.8, D12).

Four kinds, each with what a right answer holds:
- `catalog` (`cat-NN`): a paraphrase of one of a catalog spec's golden cases, on a TEST persona,
  with the form inputs that answer it; the answer's simulation should be the preview on them;
- `combined` (`com-NN`): changes no one spec covers, as `simulate_changes` takes them; the
  answer's simulation should be `run_changes` on them;
- `estimate` (`est-NN`): an amount the engines leave open (`leaves_open`: the engine's assumption
  code that leaves it out), with the expected AI estimate: its inputs, each from a named source,
  its working and its amount;
- `referral` (`out-NN`): an out-of-scope question and the catalog referral it gets.
An engine case's `differences` are the engine's month-by-month total differences on the persona's
case file as seeded, from its seeding month, in euros: what the case file's test recomputes on the
test database (tests/evals/test_eval_what_if_questions.py) and the run checks before scoring.

The owner signs the set off at the phase's end (R5); it isn't changed to fit results afterwards.
"""

from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Annotated, Final, Literal, Self

from pydantic import Field, JsonValue, StrictBool, StrictInt, model_validator

from raindeer.agents.estimates import ModelEstimateStep
from raindeer.commands._scenarios import ScenarioInputValue, ScenarioRequest
from raindeer.domain.estimates import EstimateUnit
from raindeer.domain.kinds import Locale, ScenarioType
from raindeer.domain.scenarios import SCENARIO_MONTHS, FreeChange, InputKind, check_free_changes
from raindeer.domain.values import Code, Money
from raindeer.engines.rules.inputs import Assumption
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.engines.scenarios import ChangesResult, ScenarioResult, free_change_limits
from raindeer.evals.agents.refs import Golden, GoldenSetError, PersonaName, Text, load_file
from raindeer.evals.documents.paths import REPO_DIR
from raindeer.evals.what_if.chat_cases import CaseKind, WhatIfCase
from raindeer.evals.what_if.estimate_cases import GoldenInput
from raindeer.scenarios.catalog import scenario_specs

QUESTIONS_FILE: Final = REPO_DIR / "evals" / "golden" / "what_if" / "questions.yaml"
# The id prefix of each kind.
ID_PREFIXES: Final = {
    CaseKind.CATALOG: "cat",
    CaseKind.COMBINED: "com",
    CaseKind.ESTIMATE: "est",
    CaseKind.REFERRAL: "out",
}

# Euros with cents, as `euros` writes them: "72.86", "-233.78", "0.00".
Euros = Annotated[str, Field(pattern=r"^-?\d{1,7}\.\d{2}$")]
# One per month the engine shows; None where a month has no total difference.
Differences = Annotated[
    tuple[Euros | None, ...], Field(min_length=SCENARIO_MONTHS, max_length=SCENARIO_MONTHS)
]


class QuestionsError(GoldenSetError):
    pass


def euros(written: str) -> Money:
    """`written` (`Euros`) as money."""
    try:
        cents = Decimal(written) * 100
    except InvalidOperation:
        raise ValueError(f"not an amount in euros: {written!r}") from None
    if cents != cents.to_integral_value():
        raise ValueError(f"not whole cents: {written!r}")
    return Money(cents=int(cents))


def euros_of(money: Money) -> str:
    sign = "-" if money.cents < 0 else ""
    cents = abs(money.cents)
    return f"{sign}{cents // 100}.{cents % 100:02d}"


# --- the cases ---------------------------------------------------------------------------------


class Paraphrase(Golden):
    """The spec's golden case the question says in the person's words."""

    type: ScenarioType
    golden: Code


class CatalogExpected(Golden):
    type: ScenarioType
    # As a spec's golden case writes them: money in whole euros, months as dates.
    inputs: dict[Code, date | StrictBool | StrictInt | Code]
    differences: Differences


class CombinedExpected(Golden):
    # As `simulate_changes` takes them (`check_free_changes`): money in whole euros.
    changes: tuple[dict[str, JsonValue], ...] = Field(min_length=2)
    differences: Differences


class EstimateExpected(Golden):
    """The estimate a right answer shows: its inputs with their sources named (as the labelled
    estimates of 11.5 name them), its working and its amount."""

    unit: EstimateUnit
    amount: Euros
    inputs: tuple[GoldenInput, ...] = Field(min_length=1)
    steps: tuple[ModelEstimateStep, ...] = Field(min_length=1)
    # How the amount follows, and where each value comes from (R5: parameter and section).
    derivation: Text
    sources: Text


class _Case(Golden):
    # Each kind's own literal, the union's discriminator.
    kind: str
    id: str
    persona: PersonaName
    # The UI's locale: the language asked in and answered in.
    language: Locale
    question: Text

    @model_validator(mode="after")
    def _id_names_the_kind(self) -> Self:
        prefix = ID_PREFIXES[CaseKind(self.kind)]
        if not self.id.startswith(f"{prefix}-") or not self.id[len(prefix) + 1 :].isdigit():
            raise ValueError(f"id {self.id!r}: a {self.kind} case is {prefix}-NN")
        return self


class CatalogCase(_Case):
    kind: Literal["catalog"]
    paraphrases: Paraphrase
    expected: CatalogExpected

    @model_validator(mode="after")
    def _of_a_golden_case(self) -> Self:
        spec = scenario_specs()[self.paraphrases.type]
        if all(g.name != self.paraphrases.golden for g in spec.golden_cases):
            raise ValueError(f"{spec.type.value} has no golden case {self.paraphrases.golden}")
        if self.expected.type is not self.paraphrases.type:
            raise ValueError("the expected type is the paraphrased spec's")
        return self


class CombinedCase(_Case):
    kind: Literal["combined"]
    expected: CombinedExpected


class EstimateCase(_Case):
    kind: Literal["estimate"]
    # The engine's assumption that leaves the amount out; None for an amount no engine shows at
    # all (a rent's excess over a limit, a year's rent).
    leaves_open: Assumption | None
    expected: EstimateExpected


class ReferralCase(_Case):
    kind: Literal["referral"]
    # The code in docs/catalog/referrals.yaml the answer is.
    referral: Code
    reason: Text


WhatIfQuestion = Annotated[
    CatalogCase | CombinedCase | EstimateCase | ReferralCase, Field(discriminator="kind")
]


class QuestionSet(Golden):
    version: Text
    cases: tuple[WhatIfQuestion, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_ids(self) -> Self:
        ids = [case.id for case in self.cases]
        if len(set(ids)) != len(ids):
            raise ValueError("ids must be unique")
        return self


def load_questions(path: Path = QUESTIONS_FILE) -> QuestionSet:
    return load_file(path, QuestionSet, QuestionsError)


def what_if_case(case: WhatIfQuestion) -> WhatIfCase:
    """The case as 11.6's `ask_case` asks it."""
    return WhatIfCase(case.id, case.persona, case.language, case.question, CaseKind(case.kind))


# --- what the engine gives ---------------------------------------------------------------------


def scenario_request(case: CatalogCase) -> ScenarioRequest:
    """The expected inputs as the What if form sends them: money in cents, months as ISO dates."""
    spec = scenario_specs()[case.expected.type]
    inputs: dict[str, ScenarioInputValue] = {}
    for name, value in case.expected.inputs.items():
        if spec.input(name).kind is InputKind.MONEY and isinstance(value, int):
            inputs[name] = Money(cents=value * 100)
        elif isinstance(value, date):
            inputs[name] = value.isoformat()
        else:
            inputs[name] = value
    return ScenarioRequest(type=case.expected.type, inputs=inputs)


def free_changes(case: CombinedCase, current_month: date) -> tuple[FreeChange, ...]:
    """The expected changes as `check_free_changes` accepts them. Raises ChangeRefusal."""
    limits = free_change_limits(scenario_specs().values(), REFERENCE_TABLES)
    return check_free_changes(list(case.expected.changes), limits, current_month)


def differences(result: ScenarioResult | ChangesResult) -> tuple[str | None, ...]:
    """Each month's total difference in euros, as the cases write them."""
    return tuple(
        None if month.total_difference is None else euros_of(month.total_difference)
        for month in result.months
    )
