"""AI estimates in a What if answer (ADR-0033, task 11.5): the code checks, then the second agent.

Where no engine covers an amount, the What if assistant may write a `ModelEstimate`: what it
estimates (text without digits), its unit, its amount, its inputs each with one source by the
run's handles, its working as steps, and its assumptions. `check_estimate` turns it into a domain
`Estimate` or refuses it with one fixed reason (`EstimateRefusal`):
- a digit in the subject or an assumption (`digit`);
- the amount of a benefit the engines compute: one of the three, for one of the six months from
  the run's month or without a month (`engine_covers`, D4);
- a value that isn't a decimal number within the working's digits, or an amount in more than
  cents (`invalid_number`); a month not written as its first day (`invalid_month`);
- malformed working: a name, a step's operands or places, a last step that isn't money
  (`invalid_working`);
- an input not found in its source: a stored fact's or decision's value, a parameter or a
  simulation's value exactly; a number written in the cited passage or in one of the person's
  messages, read in Finnish, Swedish and English formats (`unknown_reference`,
  `source_not_returned`, `section_not_served`, `value_not_in_source`, `unit_mismatch`);
- working that doesn't recompute to its stated results and amount (`check_working`'s reasons).

An estimate that passes goes to `verify_estimate` (prompt `verify_estimate` on the verify alias):
three runs, each reading the person's question, the estimate's subject, unit, inputs with their
sources and assumptions, never the writer's working or amount, and answering whether the sources
support it, why, and the judge's own amount. It is kept when at least two runs support it with an
amount within 1 EUR of the writer's (D6). A run whose answer is invalid twice counts as not
supporting; a model that is unavailable or refuses the request fails the verification, as the
claim verifier does.
"""

import asyncio
import json
import re
from collections.abc import Hashable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from functools import cache
from typing import Annotated, Final, Literal, Self
from uuid import UUID

import structlog
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StrictInt,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    model_validator,
)

from raindeer.agents.claims import RunEvidence, simulation_values
from raindeer.agents.handles import HANDLE, Handles
from raindeer.agents.tools import ToolParameter, ToolText, redacted
from raindeer.commands._framework import CommandServices
from raindeer.corpus.tools import Passage, passage_text, public_parameters
from raindeer.db.repositories import DecisionRepository, FactRepository
from raindeer.domain.claims import TextRun
from raindeer.domain.corpus import CorpusParameterSource
from raindeer.domain.estimates import (
    MAX_ESTIMATE_INPUTS,
    MAX_ESTIMATE_STEPS,
    MAX_STEP_OPERANDS,
    Estimate,
    EstimateCaseSource,
    EstimateInput,
    EstimateMessageSource,
    EstimateParameterSource,
    EstimateSectionSource,
    EstimateSimulationSource,
    EstimateSource,
    EstimateStep,
    EstimateUnit,
    Quantity,
    QuantityUnit,
    StepOperation,
    WorkingError,
    check_working,
)
from raindeer.domain.findings import Identifier
from raindeer.domain.kinds import BenefitCode
from raindeer.domain.models import Decision, Fact
from raindeer.domain.refs import ObjectType
from raindeer.domain.scenarios import SCENARIO_MONTHS, add_months, month_index
from raindeer.domain.statuses import DecisionStatus
from raindeer.domain.values import IntegerValue, Money, MoneyValue
from raindeer.llm.aliases import Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.errors import StructuredOutputError
from raindeer.llm.types import Message
from raindeer.prompts.registry import Prompt, load
from raindeer.queries._view import open_view
from raindeer.security.pii import RedactedText

logger = structlog.get_logger(__name__)

ESTIMATE_PROMPT: Final = ("verify_estimate", "v2")
# D6: three judge runs; kept when at least two support the estimate within a euro.
JUDGE_RUNS: Final = 3
AGREEING_RUNS: Final = 2
AMOUNT_TOLERANCE: Final = Decimal(1)

_CENTS = Decimal(100)
_MONEY_UNITS: Final = frozenset(
    {QuantityUnit.EUR, QuantityUnit.EUR_PER_MONTH, QuantityUnit.EUR_PER_DAY}
)
# The decision fields an input may read: its amounts.
_DECISION_FIELDS: Final = ("amount", "income_basis_monthly")


# --- what the model writes ---------------------------------------------------------------------


class _Written(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


_Ref = Annotated[str, StringConstraints(max_length=64)]
_Name = Annotated[str, StringConstraints(min_length=1, max_length=64)]
# A number as a decimal string ("780.00") or a whole number. A float is refused by the schema, as
# the scenario tools refuse it: it is already inexact.
_Number = StrictInt | Annotated[str, StringConstraints(max_length=40)]


class ModelCaseSource(_Written):
    type: Literal["case"]
    # The handle of a fact or a decision a tool returned.
    ref: _Ref
    # A decision's amount field (`amount`, `income_basis_monthly`); none for a fact's value.
    field: _Ref | None = None


class ModelParameterSource(_Written):
    type: Literal["parameter"]
    # The handle of a parameter `get_parameters` returned.
    ref: _Ref


class ModelSectionSource(_Written):
    type: Literal["section_version"]
    # The handle of a section version a corpus tool returned.
    ref: _Ref


class ModelMessageSource(_Written):
    """A number the person wrote in the thread."""

    type: Literal["message"]


class ModelSimulationSource(_Written):
    type: Literal["simulation"]
    # The handle of a simulation a scenario tool returned, and the value's slot name.
    ref: _Ref
    slot: _Ref


ModelEstimateSource = Annotated[
    ModelCaseSource
    | ModelParameterSource
    | ModelSectionSource
    | ModelMessageSource
    | ModelSimulationSource,
    Field(discriminator="type"),
]


# A name in the person's language for an input or a step, shown in place of its identifier
# (task 11.10a); optional, so the eval's and the labelled cases' estimates read as before.
_Label = Annotated[str, StringConstraints(min_length=1, max_length=200)]


class ModelEstimateInput(_Written):
    name: _Name
    label: _Label | None = None
    value: _Number
    unit: QuantityUnit
    source: ModelEstimateSource


class ModelEstimateStep(_Written):
    name: _Name
    label: _Label | None = None
    operation: StepOperation
    operands: list[_Name] = Field(min_length=1, max_length=MAX_STEP_OPERANDS)
    places: StrictInt | None = None
    result: _Number
    unit: QuantityUnit | None = None


class ModelEstimate(_Written):
    """An estimate as the model writes it; the What if answer's output schema embeds these."""

    subject: str = Field(min_length=1, max_length=2000)
    unit: EstimateUnit
    amount: _Number
    # The benefit whose amount it estimates, if it is one of the three, and the month it is for
    # (YYYY-MM-01): the engines' amounts are simulated, never estimated.
    benefit: Literal["yleistuki", "housing_allowance", "toimeentulotuki"] | None
    month: Annotated[str, StringConstraints(max_length=32)] | None
    inputs: list[ModelEstimateInput] = Field(min_length=1, max_length=MAX_ESTIMATE_INPUTS)
    steps: list[ModelEstimateStep] = Field(min_length=1, max_length=MAX_ESTIMATE_STEPS)
    assumptions: list[Annotated[str, StringConstraints(min_length=1, max_length=2000)]] = Field(
        max_length=6
    )


class EstimateRefusal(StrEnum):
    DIGIT = "digit"
    ENGINE_COVERS = "engine_covers"
    INVALID_NUMBER = "invalid_number"
    INVALID_MONTH = "invalid_month"
    INVALID_WORKING = "invalid_working"
    UNKNOWN_REFERENCE = "unknown_reference"
    SOURCE_NOT_RETURNED = "source_not_returned"
    SECTION_NOT_SERVED = "section_not_served"
    VALUE_NOT_IN_SOURCE = "value_not_in_source"
    UNIT_MISMATCH = "unit_mismatch"
    # `check_working`'s reasons (`WorkingRefusal`), under their own values.
    DUPLICATE_NAME = "duplicate_name"
    UNKNOWN_OPERAND = "unknown_operand"
    DIVISION_BY_ZERO = "division_by_zero"
    RESULT_MISMATCH = "result_mismatch"
    AMOUNT_MISMATCH = "amount_mismatch"
    OUT_OF_RANGE = "out_of_range"


# --- what an estimate's inputs are checked against ---------------------------------------------


@dataclass(frozen=True)
class PersonMessage:
    """One of the person's messages in the thread, as its text."""

    id: UUID
    text: str = field(repr=False)


@dataclass(frozen=True)
class EstimateSources:
    """The stored facts and decisions the run returned, by id, and the person's messages in the
    thread, oldest first: the last is the question being answered."""

    facts: Mapping[UUID, Fact] = field(default_factory=dict)
    decisions: Mapping[UUID, Decision] = field(default_factory=dict)
    messages: Sequence[PersonMessage] = ()


async def load_estimate_sources(
    services: CommandServices,
    user_id: UUID,
    evidence: RunEvidence,
    messages: Sequence[PersonMessage],
) -> EstimateSources:
    """The stored facts and decisions the run returned, read in one short transaction."""
    facts: dict[UUID, Fact] = {}
    decisions: dict[UUID, Decision] = {}
    async with open_view(services, user_id) as view:
        for ref in evidence.objects:
            if ref.type is ObjectType.FACT:
                found_fact = await view.repo(FactRepository).get(ref.id)
                if found_fact is not None:
                    facts[ref.id] = found_fact
            elif ref.type is ObjectType.DECISION:
                found_decision = await view.repo(DecisionRepository).get(ref.id)
                if found_decision is not None:
                    decisions[ref.id] = found_decision
    return EstimateSources(facts=facts, decisions=decisions, messages=tuple(messages))


# Finnish and Swedish write `1 019,50` (a plain, no-break or narrow space between thousands),
# English `1,019.50`. Digits grouped by spaces in thousands read as one number, never as several,
# as the parameter seed reads its quotes: `3 100` is 3100. Neither pattern matches inside a
# number written in the other format (`780` in `780,50`, `15.11` in `15.11.2026`, `1` in
# `1 234.56`) or digits after a letter (`m2`); a unit after one (`780e`) leaves it read.
# `1.234,56` reads as nothing: Finnish and Swedish write thousands with a space, and nothing is
# the safe failure.
_SPACE = "[ \u00a0\u202f]"
_NORDIC = re.compile(
    rf"(?<![\w,])(?<!\d\.)(\d{{1,3}}(?:{_SPACE}\d{{3}})+|\d+)(?:,(\d+))?(?![.,]\d)(?!\d)"
    rf"(?!{_SPACE}\d)"
)
_ENGLISH = re.compile(
    rf"(?<![\w.,])(?<!\d{_SPACE})(\d{{1,3}}(?:,\d{{3}})+|\d+)(?:\.(\d+))?(?![.,]\d)(?!\d)"
    rf"(?!{_SPACE}\d)"
)


def written_numbers(text: str) -> frozenset[Decimal]:
    """Every number written in `text` in Finnish, Swedish or English formats; `5 %` reads as 5.
    A number that reads differently in them (`1,019`) is found in each reading."""
    found: set[Decimal] = set()
    for pattern in (_NORDIC, _ENGLISH):
        for match in pattern.finditer(text):
            whole = re.sub(r"\D", "", match[1])
            found.add(Decimal(f"{whole}.{match[2]}" if match[2] else whole))
    return frozenset(found)


# --- the checks --------------------------------------------------------------------------------


class _Refused(Exception):
    def __init__(self, reason: EstimateRefusal) -> None:
        super().__init__(reason.value)
        self.reason = reason


_QUANTITY: Final = TypeAdapter(Quantity)
_IDENTIFIER: Final = TypeAdapter(Identifier)
_MONTH = re.compile(r"\d{4}-\d{2}-01")


def check_estimate(
    written: ModelEstimate,
    evidence: RunEvidence,
    handles: Handles,
    sources: EstimateSources,
    *,
    id: UUID,
) -> Estimate | EstimateRefusal:
    """`written` as a domain estimate with id `id`, or the first check it fails."""
    try:
        subject = _text_run(written.subject)
        assumptions = tuple(_text_run(text) for text in written.assumptions)
        month = _month(written.month)
        if _engine_covers(written, month, evidence.as_of):
            raise _Refused(EstimateRefusal.ENGINE_COVERS)
        amount = _money(written.amount)
        steps = tuple(_step(step) for step in written.steps)
        if steps[-1].unit not in (None, *_MONEY_UNITS):
            raise _Refused(EstimateRefusal.INVALID_WORKING)
        inputs = tuple(_input(item, evidence, handles, sources) for item in written.inputs)
        try:
            check_working(inputs, steps, amount)
        except WorkingError as error:
            raise _Refused(EstimateRefusal(error.reason.value)) from None
    except _Refused as refused:
        return refused.reason
    return Estimate(
        id=id,
        subject=(subject,),
        unit=written.unit,
        amount=amount,
        inputs=inputs,
        steps=steps,
        assumptions=assumptions,
    )


def _label(text: str | None) -> TextRun | None:
    """A blank label is none: the identifier is shown instead."""
    if text is None or not text.strip():
        return None
    return _text_run(text)


def _text_run(text: str) -> TextRun:
    try:
        return TextRun(text=text)
    except ValidationError:
        # The schema's length limits match TextRun's, so only a digit gets here.
        raise _Refused(EstimateRefusal.DIGIT) from None


def _month(written: str | None) -> date | None:
    if written is None:
        return None
    if not _MONTH.fullmatch(written):
        raise _Refused(EstimateRefusal.INVALID_MONTH)
    try:
        return date.fromisoformat(written)
    except ValueError:
        raise _Refused(EstimateRefusal.INVALID_MONTH) from None


def _engine_covers(written: ModelEstimate, month: date | None, as_of: date) -> bool:
    """A benefit's amount for one of the six months the engines show from the run's month. A
    benefit's amount without a month is read as covering them (ADR-0033), whatever its unit."""
    if written.benefit is None:
        return False
    if month is None:
        return True
    offset = month_index(month) - month_index(as_of)
    return 0 <= offset < SCENARIO_MONTHS


def _number(written: int | str) -> Decimal:
    try:
        number = Decimal(written) if isinstance(written, int) else Decimal(written.strip())
    except InvalidOperation:
        raise _Refused(EstimateRefusal.INVALID_NUMBER) from None
    if not number.is_finite():
        raise _Refused(EstimateRefusal.INVALID_NUMBER)
    try:
        # Digits and places as the domain's Quantity allows, so no later step can overflow.
        return _QUANTITY.validate_python(number)
    except ValidationError:
        raise _Refused(EstimateRefusal.INVALID_NUMBER) from None


def _money(written: int | str) -> Money:
    cents = _number(written) * _CENTS
    if cents != cents.to_integral_value():
        raise _Refused(EstimateRefusal.INVALID_NUMBER)
    return Money(cents=int(cents))


def _step(written: ModelEstimateStep) -> EstimateStep:
    result = _number(written.result)
    label = _label(written.label)
    try:
        return EstimateStep(
            name=written.name,
            label=label,
            operation=written.operation,
            operands=tuple(written.operands),
            places=written.places,
            result=result,
            unit=written.unit,
        )
    except ValidationError:
        raise _Refused(EstimateRefusal.INVALID_WORKING) from None


def _input(
    written: ModelEstimateInput, evidence: RunEvidence, handles: Handles, sources: EstimateSources
) -> EstimateInput:
    value = _number(written.value)
    try:
        name = _IDENTIFIER.validate_python(written.name)
    except ValidationError:
        raise _Refused(EstimateRefusal.INVALID_WORKING) from None
    source = _source(written, value, evidence, handles, sources)
    label = _label(written.label)
    try:
        return EstimateInput(name=name, label=label, value=value, unit=written.unit, source=source)
    except ValidationError:
        # The value is the parameter's (checked in `_source`), so only its unit is left.
        raise _Refused(EstimateRefusal.UNIT_MISMATCH) from None


def _resolve(ref: str, handles: Handles) -> UUID:
    found = handles.resolve(ref) if HANDLE.fullmatch(ref) else None
    if found is None:
        raise _Refused(EstimateRefusal.UNKNOWN_REFERENCE)
    return found


def _source(
    written: ModelEstimateInput,
    value: Decimal,
    evidence: RunEvidence,
    handles: Handles,
    sources: EstimateSources,
) -> EstimateSource:
    """The input's source, after finding its value there."""
    match written.source:
        case ModelCaseSource():
            return _case_source(written.source, value, written.unit, evidence, handles, sources)
        case ModelParameterSource():
            found = evidence.parameters.get(_resolve(written.source.ref, handles))
            if found is None:
                raise _Refused(EstimateRefusal.SOURCE_NOT_RETURNED)
            parameter = found.parameter
            if value != parameter.value:
                raise _Refused(EstimateRefusal.VALUE_NOT_IN_SOURCE)
            return EstimateParameterSource(
                name=parameter.name,
                value=parameter.value,
                unit=parameter.unit,
                valid_from=parameter.valid_from,
                valid_to=parameter.valid_to,
                source=parameter.source,
            )
        case ModelSectionSource():
            id = _resolve(written.source.ref, handles)
            passage = evidence.passages.get(id)
            if passage is None:
                raise _Refused(EstimateRefusal.SOURCE_NOT_RETURNED)
            if not _served(passage, evidence.as_of):
                raise _Refused(EstimateRefusal.SECTION_NOT_SERVED)
            if value not in written_numbers("\n".join(passage.subsections)):
                raise _Refused(EstimateRefusal.VALUE_NOT_IN_SOURCE)
            return EstimateSectionSource(section_version_id=id)
        case ModelMessageSource():
            # The newest of the person's messages that holds it.
            for message in reversed(sources.messages):
                if value in written_numbers(message.text):
                    return EstimateMessageSource(message_id=message.id)
            raise _Refused(EstimateRefusal.VALUE_NOT_IN_SOURCE)
        case ModelSimulationSource():
            id = _resolve(written.source.ref, handles)
            simulated = evidence.simulations.get(id)
            if simulated is None:
                raise _Refused(EstimateRefusal.SOURCE_NOT_RETURNED)
            if written.unit not in _MONEY_UNITS:
                raise _Refused(EstimateRefusal.UNIT_MISMATCH)
            slot = simulation_values(simulated.result).get(written.source.slot)
            if slot is None or _euros(slot.value) != value:
                raise _Refused(EstimateRefusal.VALUE_NOT_IN_SOURCE)
            return EstimateSimulationSource(simulation_id=id, slot=written.source.slot)


def _case_source(
    written: ModelCaseSource,
    value: Decimal,
    unit: QuantityUnit,
    evidence: RunEvidence,
    handles: Handles,
    sources: EstimateSources,
) -> EstimateCaseSource:
    """A stored fact's value, or a stored decision's amount field, of an object the run
    returned."""
    ref = evidence.object_ref(_resolve(written.ref, handles))
    if ref is None:
        raise _Refused(EstimateRefusal.SOURCE_NOT_RETURNED)
    stored: object
    if ref.type is ObjectType.FACT:
        found_fact = sources.facts.get(ref.id)
        if found_fact is None:
            raise _Refused(EstimateRefusal.SOURCE_NOT_RETURNED)
        stored = found_fact.value if written.field is None else None
    elif ref.type is ObjectType.DECISION:
        found_decision = sources.decisions.get(ref.id)
        if found_decision is None:
            raise _Refused(EstimateRefusal.SOURCE_NOT_RETURNED)
        stored = _decision_amount(found_decision, written.field)
    else:
        stored = None
    if isinstance(stored, MoneyValue) and unit not in _MONEY_UNITS:
        raise _Refused(EstimateRefusal.UNIT_MISMATCH)
    if isinstance(stored, IntegerValue) and unit in (*_MONEY_UNITS, QuantityUnit.PERCENT):
        raise _Refused(EstimateRefusal.UNIT_MISMATCH)
    if not isinstance(stored, MoneyValue | IntegerValue) or _euros(stored) != value:
        raise _Refused(EstimateRefusal.VALUE_NOT_IN_SOURCE)
    return EstimateCaseSource(object=ref, field=written.field)


def _decision_amount(decision: Decision, field_: str | None) -> MoneyValue | None:
    """One of a decision's amounts; none of a dismissed decision (as its slots read nothing)."""
    if decision.status is DecisionStatus.DISMISSED or field_ not in _DECISION_FIELDS:
        return None
    money = decision.amount if field_ == "amount" else decision.income_basis_monthly
    return None if money is None else MoneyValue(value=money)


def _euros(value: object) -> Decimal | None:
    """A money value in euros, a count as its number; None for any other value."""
    match value:
        case MoneyValue():
            return Decimal(value.value.cents) / _CENTS
        case IntegerValue():
            return Decimal(value.value)
    return None


def _served(found: Passage, as_of: date) -> bool:
    """In force on `as_of`, validity half-open (ADR-0020), and not a repeal (as a legal claim's
    citation is checked, `agents/claims.py`)."""
    in_force = found.valid_from <= as_of and (found.valid_to is None or as_of < found.valid_to)
    return in_force and not found.repealed


# --- the second agent --------------------------------------------------------------------------


class EstimateVerdict(StrEnum):
    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"


class EstimateReason(StrEnum):
    STATED = "stated"
    NOT_STATED = "not_stated"
    WRONG_RULE = "wrong_rule"
    INPUT_MISUSED = "input_misused"
    ENGINE_COVERS = "engine_covers"


_EUROS = re.compile(r"-?\d{1,12}(\.\d{1,6})?")


class EstimateJudgement(BaseModel):
    """The judge's structured answer for one estimate, with its own amount in euros."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    verdict: EstimateVerdict
    reason: EstimateReason
    amount: str | None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        # An answer at odds with itself is invalid, so its estimate is not kept on a guess.
        if (self.verdict is EstimateVerdict.SUPPORTED) != (self.reason is EstimateReason.STATED):
            raise ValueError("stated goes with supported, and only with it")
        if self.amount is not None and not _EUROS.fullmatch(self.amount):
            raise ValueError('amount is a decimal string with a point, such as "1234.50"')
        if self.verdict is EstimateVerdict.SUPPORTED and self.amount is None:
            raise ValueError("a supported estimate has your amount")
        return self

    def euros(self) -> Decimal | None:
        return None if self.amount is None else Decimal(self.amount)


@dataclass(frozen=True)
class EstimateVerification:
    # One per run, in run order; None where the judge's answer was invalid twice.
    judgements: tuple[EstimateJudgement | None, ...]
    kept: bool
    # The judge's alias, from its prompt.
    alias: Alias


@cache
def estimate_prompt() -> Prompt:
    return load(*ESTIMATE_PROMPT)


def supports(judgement: EstimateJudgement | None, amount: Money) -> bool:
    """A run that supports the estimate with an amount within a euro of `amount`."""
    if judgement is None or judgement.verdict is not EstimateVerdict.SUPPORTED:
        return False
    own = judgement.euros()
    return own is not None and abs(own - Decimal(amount.cents) / _CENTS) <= AMOUNT_TOLERANCE


async def verify_estimate(
    llm: LlmClient,
    estimate: Estimate,
    evidence: RunEvidence,
    handles: Handles,
    messages: Sequence[PersonMessage],
    *,
    correlation_id: str | None = None,
) -> EstimateVerification:
    """Judge a checked estimate three times and keep it when two runs support it within a euro.
    `messages` are the person's messages in the thread, the question last; the evidence holds
    every source its inputs read (`check_estimate` made sure).

    Raises ModelUnavailableError, ModelRequestError or EgressRefusedError from a judge call."""
    shown = await _shown(estimate, evidence, handles, messages)
    try:
        async with asyncio.TaskGroup() as group:
            tasks = [
                group.create_task(_judge(llm, shown, run, correlation_id))
                for run in range(1, JUDGE_RUNS + 1)
            ]
    except ExceptionGroup as failed:
        # The first model error, as one call would raise it; the group cancelled the others.
        raise failed.exceptions[0] from None
    judgements = tuple(task.result() for task in tasks)
    agreeing = sum(supports(judgement, estimate.amount) for judgement in judgements)
    return EstimateVerification(
        judgements=judgements, kept=agreeing >= AGREEING_RUNS, alias=estimate_prompt().alias
    )


@dataclass(frozen=True)
class _Shown:
    """What every run reads: the question, the estimate without its results, its sources."""

    question: RedactedText
    estimate: RedactedText
    sources: tuple[ToolText, ...]


async def _judge(
    llm: LlmClient, shown: _Shown, run: int, correlation_id: str | None
) -> EstimateJudgement | None:
    prompt = estimate_prompt()
    # The run number makes each run's request its own, so each is recorded (ADR-0013).
    system, instruction = prompt.render(run=str(run))
    messages = [
        system,
        Message("user", await redacted(instruction.content)),
        Message("user", shown.question),
        Message("user", shown.estimate),
        *(Message("user", source) for source in shown.sources),
    ]
    try:
        result = await llm.structured(
            prompt.alias,
            messages,
            EstimateJudgement,
            prompt.context(correlation_id),
            temperature=prompt.temperature,
        )
    except StructuredOutputError:
        logger.warning("estimates.invalid_answer", correlation_id=correlation_id, run=run)
        return None
    return result.output


async def _shown(
    estimate: Estimate,
    evidence: RunEvidence,
    handles: Handles,
    messages: Sequence[PersonMessage],
) -> _Shown:
    """The estimate as JSON, each input's source numbered by its place among the source messages
    (0 for the question), and those messages: each source once, in the inputs' order.

    Names, units, fields and slots are JSON keys: redaction never takes a key for a name, and it
    took `eur_per_month` as a value for one."""
    if not messages:
        raise ValueError("an estimate is judged against the person's question")
    question = messages[-1]
    by_id = {message.id: message for message in messages}
    sources: list[ToolText] = []
    numbers: dict[Hashable, int] = {}
    inputs: dict[str, JsonValue] = {}
    for item in estimate.inputs:
        key, reads = _source_reads(item.source, evidence, handles)
        if isinstance(item.source, EstimateMessageSource) and item.source.message_id == question.id:
            number = 0
        else:
            if key not in numbers:
                numbers[key] = len(sources) + 1
                sources.extend(await _source_texts(item.source, evidence, handles, by_id))
            number = numbers[key]
        shown: dict[str, JsonValue] = {item.unit.value: str(item.value), "source": number}
        if reads:
            shown["reads"] = reads
        # Only when written, so an unlabelled estimate reads as before (task Q.3, L13).
        if item.label is not None:
            shown["label"] = item.label.text
        inputs[item.name] = shown
    first = evidence.as_of.replace(day=1)
    data = {
        "estimate_of": {estimate.unit.value: " ".join(run.text for run in estimate.subject)},
        "engine_months": {
            "first": first.isoformat(),
            "last": add_months(first, SCENARIO_MONTHS - 1).isoformat(),
        },
        "inputs": inputs,
        "assumptions": [run.text for run in estimate.assumptions],
    }
    # The subject and assumptions are model output, the values the user's: redacted.
    return _Shown(
        question=await redacted(question.text),
        estimate=await redacted(json.dumps(data, ensure_ascii=False)),
        sources=tuple(sources),
    )


def _tool_parameter(source: EstimateParameterSource, evidence: RunEvidence) -> ToolParameter:
    for found in evidence.parameters.values():
        parameter = found.parameter
        if parameter.name == source.name and parameter.valid_from == source.valid_from:
            return found
    raise ValueError(f"the run returned no parameter {source.name}")


def _source_reads(
    source: EstimateSource, evidence: RunEvidence, handles: Handles
) -> tuple[Hashable, dict[str, JsonValue]]:
    """A key for the source, the same for every input reading it, and what the input reads
    there: a fact's `value`, a decision's field, a `parameter` or a simulation's slot, each with
    the handle of what holds it."""
    match source:
        case EstimateCaseSource():
            read = source.field or "value"
            return ("case", source.object), {read: handles.handle(source.object.id)}
        case EstimateParameterSource():
            id = _tool_parameter(source, evidence).id
            return ("parameter", id), {"parameter": handles.handle(id)}
        case EstimateSectionSource():
            return ("section", source.section_version_id), {}
        case EstimateMessageSource():
            return ("message", source.message_id), {}
        case EstimateSimulationSource():
            handle = handles.handle(source.simulation_id)
            return ("simulation", source.simulation_id), {source.slot: handle}


async def _source_texts(
    source: EstimateSource,
    evidence: RunEvidence,
    handles: Handles,
    messages: Mapping[UUID, PersonMessage],
) -> list[ToolText]:
    """What the judge reads a source in: the outputs that returned a case object, as the model
    read them; a parameter as public JSON, with the section it is written in when the run
    retrieved it; a passage as corpus text; a simulation's output; a message redacted."""
    match source:
        case EstimateCaseSource():
            return list(evidence.objects[source.object])
        case EstimateParameterSource():
            found = _tool_parameter(source, evidence)
            benefit = BenefitCode(found.parameter.name.split(".")[0])
            month = evidence.as_of.replace(day=1)
            texts: list[ToolText] = [
                public_parameters(benefit, month, [(found.id, found.parameter)], handles)
            ]
            written_in = found.parameter.source
            if isinstance(written_in, CorpusParameterSource):
                passage = evidence.passages.get(written_in.section_version_id)
                if passage is not None:
                    texts.append(passage_text(passage, evidence.language))
            return texts
        case EstimateSectionSource():
            return [passage_text(evidence.passages[source.section_version_id], evidence.language)]
        case EstimateMessageSource():
            return [await redacted(messages[source.message_id].text)]
        case EstimateSimulationSource():
            return [evidence.simulations[source.simulation_id].text]
