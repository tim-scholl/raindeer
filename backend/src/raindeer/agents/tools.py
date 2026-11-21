"""The agents' tool registry (ADR-0023, task 7.6).

Each tool is a typed function with a Pydantic argument model and a description:
- read tools over the view queries and the corpus tools. Each opens its own short read
  transaction, so none is held across the model call that follows;
- command tools, one per command an agent may call. Each runs through the dispatcher as
  `Actor.agent(<name>)` under the command's agent mode: `propose` records a proposal the user
  confirms, `direct` runs. A `forbidden` command is never a tool;
- the What if assistant's scenario tools (ADR-0033, task 11.4): a catalog type's preview, free-form
  changes and the reviewed parameters. They compute and read; they store nothing.

A tool's result reaches the model as typed text: case-file data redacted (in a worker thread),
corpus text public. Ids in it are the run's handles (`agents/handles.py`).
"""

import asyncio
import json
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation, Overflow
from typing import Annotated, Any, Final, Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StrictBool,
    StrictInt,
    StringConstraints,
    ValidationError,
)

from raindeer.agents.handles import Handles
from raindeer.commands._benefits import read_case_file
from raindeer.commands._framework import (
    Actor,
    AgentMode,
    CommandInput,
    CommandServices,
    CommandSpec,
    InvalidInputError,
    NotImplementedYetError,
    ObjectNotFoundError,
    TransitionNotAllowedError,
    dispatch,
    recorded_proposal,
)
from raindeer.commands._scenarios import ScenarioInputValue, ScenarioRequest, typed_inputs
from raindeer.commands.corpus.embed_chunks import Embedder
from raindeer.corpus import tools as corpus_tools
from raindeer.corpus.tools import (
    AgentCorpusResult,
    Passage,
    PassageLinks,
    PassageSearch,
    Reranker,
    Unserved,
    public_parameters,
    public_result,
)
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.corpus import (
    BenefitTag,
    Language,
    ServedParameter,
    StatuteId,
)
from raindeer.domain.estimates import CatalogSimulation, ChangesSimulation, Simulation
from raindeer.domain.kinds import BenefitCode, ScenarioType
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.scenarios import (
    ChangeLimit,
    ChangeMode,
    ChangeRefusal,
    FreeChange,
    InputKind,
    ResolvedChange,
    ScenarioInputError,
    ScenarioSpec,
    check_free_changes,
    month_index,
)
from raindeer.domain.values import (
    BooleanValue,
    Code,
    CodeValue,
    FactValue,
    IntegerValue,
    Money,
    MoneyValue,
)
from raindeer.engines.rules import case_inputs
from raindeer.engines.rules.inputs import Earner, IncomeKind, MonthInputs
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.engines.scenarios import (
    Baseline,
    BenefitMonth,
    ChangesResult,
    MonthResult,
    ScenarioResult,
    baseline_from_case,
    free_change_limits,
    run,
    run_changes,
)
from raindeer.llm.types import ToolSpec
from raindeer.queries._items import FactItem, fact_item, open_facts
from raindeer.queries._view import ViewContext, ViewNotFoundError, open_view
from raindeer.queries.benefits import load_benefit_cards
from raindeer.queries.decisions import load_decision
from raindeer.queries.documents import load_document
from raindeer.queries.drafts import load_draft, load_drafts
from raindeer.queries.timeline import load_timeline
from raindeer.scenarios.catalog import scenario_specs
from raindeer.security.outbound import OutboundText
from raindeer.security.pii import RedactedText, redact
from raindeer.security.public import PublicText

# How many passages `search_corpus` returns at most; the corpus tool allows more.
SEARCH_LIMIT = 8

# Shown to the model for each command it may call. A command that agents may call needs an entry
# here before it is offered (a test checks); its own module docstring is written for developers.
COMMAND_DESCRIPTIONS: dict[str, str] = {
    "add_obligation": "Propose a recurring obligation for the user to confirm.",
    "answer_onboarding": "Propose an answer to an onboarding question for the user to confirm.",
    "create_draft": (
        "Create a new draft from its catalog spec: a data request from nothing, the other types "
        "from a decision. Without a type, the decision's appeal by its appeal route."
    ),
    "discard_draft": "Discard a draft the user no longer needs.",
    "dismiss_deadline": "Propose dismissing a proposed deadline; the user confirms.",
    "generate_draft_text": (
        "Ask for the written passages of a draft started from a decision: they are written and "
        "checked in the background and appear in the draft when ready."
    ),
    "track_deadline": "Propose tracking a proposed deadline; the user confirms.",
    "update_draft_fields": (
        "Set choice fields of a draft that is still being written; only the user writes text."
    ),
}

type ToolText = PublicText | RedactedText | OutboundText


async def redacted(text: str) -> RedactedText:
    """`redact` in a worker thread: spaCy is CPU-bound and would block the event loop."""
    return await asyncio.to_thread(redact, text)


@dataclass(frozen=True)
class ToolContext:
    """What a tool call works with: the run's user, time and handles, and the call's position."""

    services: CommandServices
    embedder: Embedder
    reranker: Reranker
    # A command tool's actor (`Actor.agent`).
    agent: str
    user_id: UUID
    # The chat turn or job the run belongs to; command idempotency keys derive from it.
    turn_id: UUID
    correlation_id: UUID
    as_of: date
    language: Language
    handles: Handles
    # The call's position in the turn, from 1 (`call-1`, ADR-0023 amendment 2026-11-02).
    position: int = 0

    @property
    def idempotency_key(self) -> UUID:
        """The same for the same call of a replayed turn, so it doesn't act twice."""
        return uuid5(self.turn_id, f"call-{self.position}")


@dataclass(frozen=True)
class ToolSimulation:
    """A simulation a scenario tool computed (ADR-0033): as a What if answer holds it, the
    engine's result its slots read, and the output the model read it in."""

    simulation: Simulation
    result: ScenarioResult | ChangesResult
    text: ToolText = field(repr=False)


@dataclass(frozen=True)
class ToolParameter:
    """A reviewed parameter `get_parameters` returned, under its id (`parameter_id`)."""

    id: UUID
    parameter: ServedParameter


type ToolResult = ToolSimulation | ToolParameter


@dataclass(frozen=True)
class ToolOutput:
    text: ToolText = field(repr=False)
    # The case-file objects the call returned, for the chat stream's object cards.
    objects: tuple[ObjectRef, ...] = ()
    # A fixed code when the call was refused (`not_found`, `invalid_transition`, ...).
    error: str | None = None
    # The section versions a corpus tool returned: what a `legal` claim may cite (ADR-0024).
    passages: tuple[Passage, ...] = ()
    # What a scenario tool returned: what a `calculation` claim may cite and a What if slot read.
    results: tuple[ToolResult, ...] = ()


@dataclass(frozen=True)
class Tool[A: BaseModel]:
    name: str
    description: str
    arguments: type[A]
    run: Callable[[ToolContext, A], Awaitable[ToolOutput]]

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(name=self.name, description=self.description, parameters=self.arguments)


# View fields the agents aren't shown: `FactItem.periodic` is for the file screen (task 10.6),
# the timeline's `events` for the timeline screen (task 10.7) and the draft's
# `pdf_missing_characters` for its download (task 9.7); every recorded agent request predates
# them, so leaving them out keeps those requests the same.
_FACTS_NOT_SHOWN: Final = {"facts": {"__all__": {"periodic"}}}
_TIMELINE_NOT_SHOWN: Final = {"events": True}
_DRAFT_NOT_SHOWN: Final = {"pdf_missing_characters": True}


async def case_output(
    ctx: ToolContext,
    result: BaseModel,
    objects: Iterable[ObjectRef] = (),
    exclude: Mapping[str, Any] | None = None,
) -> ToolOutput:
    """A case-file result: JSON with handles, redacted; `exclude` as Pydantic takes it."""
    data = result.model_dump(mode="python", exclude=exclude) if exclude else result
    text = json.dumps(ctx.handles.jsonable(data), ensure_ascii=False)
    return ToolOutput(text=await redacted(text), objects=tuple(objects))


async def error_output(code: str) -> ToolOutput:
    return ToolOutput(text=await redacted(json.dumps({"error": code})), error=code)


# --- read tools over the views ----------------------------------------------------------------


class _Arguments(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class NoArguments(_Arguments):
    pass


class DecisionArguments(_Arguments):
    decision_id: UUID


class DocumentArguments(_Arguments):
    document_id: UUID


class DraftArguments(_Arguments):
    draft_id: UUID


async def _in_view[R: BaseModel](
    ctx: ToolContext, load: Callable[[ViewContext], Awaitable[R]]
) -> R | None:
    """`load` in a read transaction of its own; None when the object isn't the user's."""
    try:
        async with open_view(ctx.services, ctx.user_id) as view:
            return await load(view)
    except ViewNotFoundError:
        return None


async def _get_decision(ctx: ToolContext, args: DecisionArguments) -> ToolOutput:
    found = await _in_view(ctx, lambda view: load_decision(view, args.decision_id))
    if found is None:
        return await error_output(ObjectNotFoundError.code)
    objects = [ObjectRef(type=ObjectType.DECISION, id=found.id)]
    # Its deadlines are in the result too: a claim may name their due dates (task 7.11).
    objects += [ObjectRef(type=ObjectType.DEADLINE, id=d.id) for d in found.deadlines]
    return await case_output(ctx, found, objects)


async def _get_document(ctx: ToolContext, args: DocumentArguments) -> ToolOutput:
    found = await _in_view(ctx, lambda view: load_document(view, args.document_id))
    if found is None:
        return await error_output(ObjectNotFoundError.code)
    objects = [ObjectRef(type=ObjectType.DOCUMENT, id=found.document.id)]
    objects += [ObjectRef(type=ObjectType.DECISION, id=d.id) for d in found.decisions]
    objects += [ObjectRef(type=ObjectType.FACT, id=f.id) for f in found.facts]
    return await case_output(ctx, found, objects, exclude=_FACTS_NOT_SHOWN)


async def _get_draft(ctx: ToolContext, args: DraftArguments) -> ToolOutput:
    found = await _in_view(ctx, lambda view: load_draft(view, args.draft_id))
    if found is None:
        return await error_output(ObjectNotFoundError.code)
    return await case_output(
        ctx, found, [ObjectRef(type=ObjectType.DRAFT, id=found.id)], exclude=_DRAFT_NOT_SHOWN
    )


_TIMELINE_TYPES = {
    "deadline": ObjectType.DEADLINE,
    "obligation": ObjectType.OBLIGATION,
    "draft_reply": ObjectType.DRAFT,
}


async def _list_deadlines(ctx: ToolContext, args: NoArguments) -> ToolOutput:
    timeline = await _in_view(ctx, load_timeline)
    if timeline is None:
        return await error_output(ObjectNotFoundError.code)
    objects = [ObjectRef(type=_TIMELINE_TYPES[e.kind], id=e.id) for e in timeline.entries]
    return await case_output(ctx, timeline, objects, exclude=_TIMELINE_NOT_SHOWN)


class FactList(BaseModel):
    facts: list[FactItem]


async def _list_facts(ctx: ToolContext, args: NoArguments) -> ToolOutput:
    async def load(view: ViewContext) -> FactList:
        return FactList(facts=[fact_item(fact) for fact in await open_facts(view)])

    facts = await _in_view(ctx, load)
    if facts is None:
        return await error_output(ObjectNotFoundError.code)
    objects = [ObjectRef(type=ObjectType.FACT, id=item.id) for item in facts.facts]
    return await case_output(ctx, facts, objects, exclude=_FACTS_NOT_SHOWN)


async def _list_drafts(ctx: ToolContext, args: NoArguments) -> ToolOutput:
    drafts = await _in_view(ctx, load_drafts)
    if drafts is None:
        return await error_output(ObjectNotFoundError.code)
    objects = [ObjectRef(type=ObjectType.DRAFT, id=draft.id) for draft in drafts.drafts]
    return await case_output(ctx, drafts, objects)


async def _list_benefits(ctx: ToolContext, args: NoArguments) -> ToolOutput:
    benefits = await _in_view(ctx, load_benefit_cards)
    if benefits is None:
        return await error_output(ObjectNotFoundError.code)
    objects: list[ObjectRef] = []
    for item in benefits.benefits:
        objects.append(ObjectRef(type=ObjectType.BENEFIT, id=item.id))
        if item.latest_decision is not None:
            objects.append(ObjectRef(type=ObjectType.DECISION, id=item.latest_decision.id))
    return await case_output(ctx, benefits, objects)


READ_TOOLS: tuple[Tool[Any], ...] = (
    Tool(
        "get_decision",
        "A decision in the user's case file: dates, amount, legal basis, appeal instructions "
        "and its deadlines.",
        DecisionArguments,
        _get_decision,
    ),
    Tool(
        "get_document",
        "A document in the user's case file and the values read from it.",
        DocumentArguments,
        _get_document,
    ),
    Tool("get_draft", "A draft and its fields.", DraftArguments, _get_draft),
    Tool(
        "list_deadlines",
        "The user's deadlines, recurring obligations and reply dates, in date order.",
        NoArguments,
        _list_deadlines,
    ),
    Tool("list_facts", "The facts in the user's case file.", NoArguments, _list_facts),
    Tool("list_drafts", "The user's drafts.", NoArguments, _list_drafts),
    Tool(
        "list_benefits",
        "The user's benefits, each with its latest decision.",
        NoArguments,
        _list_benefits,
    ),
)


# --- corpus tools ------------------------------------------------------------------------------


class SectionArguments(_Arguments):
    statute_id: StatuteId
    # A key like `8a` or `2:16`, or a label like `8 a §`.
    section: str = Field(min_length=1, max_length=32)


class SearchArguments(_Arguments):
    query: str = Field(min_length=1, max_length=500)
    benefit: BenefitTag | None = None
    statutes: list[StatuteId] | None = None
    k: int = Field(default=5, ge=1, le=SEARCH_LIMIT)


class ExpandArguments(_Arguments):
    section_version_id: UUID


async def _corpus_output(ctx: ToolContext, result: AgentCorpusResult) -> ToolOutput:
    return ToolOutput(text=public_result(result, ctx.handles), passages=_passages(result))


def _passages(result: AgentCorpusResult) -> tuple[Passage, ...]:
    match result:
        case Passage():
            return (result,)
        case PassageSearch():
            return result.passages
        case PassageLinks():
            return result.references + result.referenced_by
        case _:
            return ()


async def _get_section(ctx: ToolContext, args: SectionArguments) -> ToolOutput:
    async with ctx.services.session_factory() as session, session.begin():
        corpus = CorpusRepository(session)
        try:
            found = await corpus_tools.get_section(
                corpus, args.statute_id, args.section, ctx.as_of, ctx.language
            )
        except ValidationError:
            raise
        except ValueError:
            # Neither a key nor a label: the corpus has no such section.
            return await _corpus_output(ctx, Unserved.NOT_FOUND)
        if isinstance(found, Unserved):
            return await _corpus_output(ctx, found)
        located = (await corpus.located([found.id]))[found.id]
    return await _corpus_output(ctx, Passage.located(located))


async def _search_corpus(ctx: ToolContext, args: SearchArguments) -> ToolOutput:
    # Holds its read transaction across its embed and rerank calls (corpus tables only, about a
    # second; ADR-0023 amendment, task 7.6).
    async with ctx.services.session_factory() as session, session.begin():
        result = await corpus_tools.search_corpus(
            CorpusRepository(session),
            args.query,
            ctx.as_of,
            ctx.language,
            embedder=ctx.embedder,
            reranker=ctx.reranker,
            benefit=args.benefit,
            statutes=args.statutes,
            k=args.k,
            correlation_id=str(ctx.correlation_id),
        )
    passages = tuple(
        Passage.of(hit.statute_id, hit.section_key, hit.label, hit.section_version)
        for hit in result.hits
    )
    return await _corpus_output(ctx, PassageSearch(passages=passages, reranked=result.reranked))


async def _expand(ctx: ToolContext, args: ExpandArguments) -> ToolOutput:
    async with ctx.services.session_factory() as session, session.begin():
        found = await corpus_tools.expand(
            CorpusRepository(session), args.section_version_id, ctx.as_of
        )
    if isinstance(found, Unserved):
        return await _corpus_output(ctx, found)
    links = PassageLinks(
        references=tuple(Passage.located(s) for s in found.references),
        referenced_by=tuple(Passage.located(s) for s in found.referenced_by),
    )
    return await _corpus_output(ctx, links)


CORPUS_TOOLS: tuple[Tool[Any], ...] = (
    Tool(
        "get_section",
        "The wording of a statute section served on the case's date.",
        SectionArguments,
        _get_section,
    ),
    Tool(
        "search_corpus",
        "Search the statutes for the sections that best answer a question.",
        SearchArguments,
        _search_corpus,
    ),
    Tool(
        "expand",
        "The sections a section version cites, and those citing it, served on the case's date.",
        ExpandArguments,
        _expand,
    ),
)


# --- scenario tools (the What if assistant's, ADR-0033) ----------------------------------------
#
# They compute for the six months from the month of the run's `as_of` (the turn's day), over the
# case file and the reviewed parameters, as `POST /v1/scenarios/preview` does from the clock's.
# The model writes money as euros in a decimal string (or a whole number), never a float.

INVALID_INPUT: Final = "invalid_input"
INVALID_CHANGE: Final = "invalid_change"
_EUROS = 'an amount in euros as a decimal string, such as "1600.00"'
# A parameter's id is derived from its name and period, so a stored slot names it in any run.
_PARAMETER_IDS: Final = uuid5(NAMESPACE_URL, "raindeer:served-parameter")

type _FormValue = StrictBool | StrictInt | Annotated[str, StringConstraints(max_length=64)]


def parameter_id(parameter: ServedParameter) -> UUID:
    """The id a parameter's period has in every run (a served parameter carries none)."""
    return uuid5(_PARAMETER_IDS, f"{parameter.name}@{parameter.valid_from.isoformat()}")


def _simulation_id(ctx: ToolContext) -> UUID:
    """The same for the same call of a replayed turn, as the call's idempotency key."""
    return uuid5(ctx.idempotency_key, "simulation")


def _euros(money: Money | None) -> str | None:
    return None if money is None else str(Decimal(money.cents).scaleb(-2))


def _value_data(value: FactValue) -> JsonValue:
    match value:
        case MoneyValue():
            return _euros(value.value)
        case IntegerValue() | BooleanValue() | CodeValue():
            return value.value
    raise ValueError(f"a scenario change doesn't set a {value.type}")


def _change_data(change: ResolvedChange) -> dict[str, JsonValue]:
    data: dict[str, JsonValue] = {
        "fact_key": change.fact_key,
        "mode": change.mode.value,
        "value": _value_data(change.value),
        "first_month": change.first_month.isoformat(),
    }
    if change.months is not None:
        data["months"] = change.months
    if change.restore_month is not None:
        data["restore_month"] = change.restore_month.isoformat()
    return data


def _benefit_data(item: BenefitMonth) -> dict[str, JsonValue]:
    data: dict[str, JsonValue] = {
        "baseline": _euros(item.baseline.amount),
        "scenario": _euros(item.scenario.amount),
        "difference": _euros(item.difference),
    }
    for name, side in (("baseline", item.baseline), ("scenario", item.scenario)):
        if side.reason is not None:
            data[f"{name}_reason"] = side.reason.value
        if side.missing:
            data[f"{name}_missing"] = list(side.missing)
        if not side.applies:
            data[f"{name}_applies"] = False
    return data


def _month_data(month: MonthResult) -> dict[str, JsonValue]:
    data: dict[str, JsonValue] = {"month": month.month.isoformat()}
    for item in month.benefits:
        data[item.benefit.value] = _benefit_data(item)
    data["wages"] = _euros(month.scenario_wages)
    data["baseline_wages"] = _euros(month.baseline_wages)
    data["baseline_total"] = _euros(month.baseline_total)
    data["scenario_total"] = _euros(month.scenario_total)
    data["total_difference"] = _euros(month.total_difference)
    return data


def simulation_data(handle: str, result: ScenarioResult | ChangesResult) -> dict[str, JsonValue]:
    """A simulation as the model reads it, under its handle: amounts in euros as decimal strings
    (None where the rules give none, with their reason), each month under `m1`..`m6` keyed as its
    slots are named (`months.m2.housing_allowance.scenario` is the slot
    `simulation.m2.housing_allowance.scenario`; `wages` the scenario's), and the assumption codes
    the benefits' traces list, each with its benefits."""
    data: dict[str, JsonValue] = {"simulation": handle}
    if isinstance(result, ScenarioResult):
        data["type"] = result.type.value
    data["current_month"] = result.current_month.isoformat()
    data["changes"] = [_change_data(change) for change in result.changes]
    data["months"] = {
        f"m{number}": _month_data(month) for number, month in enumerate(result.months, start=1)
    }
    data["total_difference"] = _euros(result.total_difference)
    if isinstance(result, ScenarioResult):
        data["what_changes"] = list(result.what_changes)
    # Each code as a key, with the benefits whose traces list it: redaction never takes a JSON key
    # for a name (ADR-0017 amendment 2026-11-06), and took `rent_above_norm` in a list for one.
    assumptions: dict[str, list[JsonValue]] = {}
    for item in result.traces:
        for code in sorted({*item.baseline.assumptions, *item.scenario.assumptions}):
            assumptions.setdefault(code.value, []).append(item.benefit.value)
    data["assumptions"] = {code: assumptions[code] for code in sorted(assumptions)}
    return data


async def simulation_text(handle: str, result: ScenarioResult | ChangesResult) -> RedactedText:
    """The simulation's output redacted, with its handle first, or last when redaction took the
    handle for a name there: it does so by context (16 of 600 outputs with the handle first, 4
    with this fallback, measured in task 11.4), and a calculation claim can cite only a handle
    the model read. When neither keeps it, the first."""
    data = simulation_data(handle, result)
    first = await redacted(json.dumps(data, ensure_ascii=False))
    if f'"{handle}"' in first:
        return first
    body = {key: value for key, value in data.items() if key != "simulation"}
    last = await redacted(json.dumps({**body, "simulation": handle}, ensure_ascii=False))
    return last if f'"{handle}"' in last else first


async def _simulation_output(
    ctx: ToolContext, simulation: Simulation, result: ScenarioResult | ChangesResult
) -> ToolOutput:
    text = await simulation_text(ctx.handles.handle(simulation.id), result)
    found = ToolSimulation(simulation=simulation, result=result, text=text)
    return ToolOutput(text=text, results=(found,))


async def _refusal_output(code: str, details: dict[str, JsonValue]) -> ToolOutput:
    """A refused input or change, named, with the domain's fixed reason (no case-file value)."""
    text = json.dumps({"error": code, **details}, ensure_ascii=False)
    return ToolOutput(text=await redacted(text), error=code)


async def _input_refused(error: ScenarioInputError) -> ToolOutput:
    return await _refusal_output(INVALID_INPUT, {"input": error.input_name, "reason": error.reason})


async def _change_refused(refusal: ChangeRefusal) -> ToolOutput:
    details: dict[str, JsonValue] = {"field": refusal.field, "reason": refusal.reason}
    if refusal.index is not None:
        details = {"change": refusal.index, **details}
    return await _refusal_output(INVALID_CHANGE, details)


async def _baseline(ctx: ToolContext) -> tuple[Baseline, list[ServedParameter]] | None:
    """The six months from the run's month and every reviewed parameter period, as the preview
    reads them (`compute_scenario`); None when the user is gone. Computed after the read."""
    try:
        async with open_view(ctx.services, ctx.user_id) as view:
            case = await read_case_file(view.session, view.cipher)
            parameters = await CorpusRepository(view.session).reviewed_parameter_periods()
    except ViewNotFoundError:
        return None
    month = ctx.as_of.replace(day=1)
    return baseline_from_case(case, month, parameters, REFERENCE_TABLES), parameters


class PreviewArguments(_Arguments):
    type: ScenarioType
    inputs: Annotated[dict[Code, _FormValue], Field(max_length=32)]


def _money_input(name: str, value: bool | int | str) -> Money:
    """Euros as the model writes them, in cents; the spec checks the limits."""
    if isinstance(value, bool):
        raise ScenarioInputError(name, _EUROS)
    try:
        euros = Decimal(value) if isinstance(value, int) else Decimal(value.strip())
    except InvalidOperation:
        raise ScenarioInputError(name, _EUROS) from None
    if not euros.is_finite():
        raise ScenarioInputError(name, _EUROS)
    try:
        cents = euros * 100
    except Overflow:
        raise ScenarioInputError(name, _EUROS) from None
    if cents != cents.to_integral_value():
        raise ScenarioInputError(name, "an amount in whole cents")
    return Money(cents=int(cents))


def _form_inputs(
    spec: ScenarioSpec, given: Mapping[str, _FormValue]
) -> dict[str, ScenarioInputValue]:
    """The inputs as the What if form sends them: money in cents."""
    inputs: dict[str, ScenarioInputValue] = {}
    for name, value in given.items():
        try:
            money = spec.input(name).kind is InputKind.MONEY
        except KeyError:
            money = False  # the spec names an unknown input
        inputs[name] = _money_input(name, value) if money else value
    return inputs


async def _preview_scenario(ctx: ToolContext, args: PreviewArguments) -> ToolOutput:
    spec = scenario_specs().get(args.type)
    if spec is None:
        return await error_output("no_spec")
    try:
        request = ScenarioRequest(type=args.type, inputs=_form_inputs(spec, args.inputs))
        inputs = typed_inputs(spec, request.inputs)
    except ScenarioInputError as error:
        return await _input_refused(error)
    loaded = await _baseline(ctx)
    if loaded is None:
        return await error_output(ObjectNotFoundError.code)
    baseline, parameters = loaded
    try:
        result = run(spec, inputs, baseline, parameters, REFERENCE_TABLES)
    except ScenarioInputError as error:
        return await _input_refused(error)
    simulation = CatalogSimulation(
        id=_simulation_id(ctx),
        type=args.type,
        inputs=request.model_dump(mode="json")["inputs"],
        result=result.to_json(),
    )
    return await _simulation_output(ctx, simulation, result)


class ChangeArguments(_Arguments):
    fact_key: str = Field(max_length=64)
    mode: Literal["set", "add"] | None = None
    # Money in euros as a decimal string or a whole number; a count; a code.
    value: StrictInt | Annotated[str, StringConstraints(max_length=64)]
    # YYYY-MM-01.
    first_month: str = Field(max_length=32)
    # None: until the last month shown.
    months: StrictInt | None = None


class SimulateArguments(_Arguments):
    # Their number is the domain's to check, so a refusal names it.
    changes: list[ChangeArguments]


# No limit is near a trillion euros or a trillionth of one; beyond them, an amount's cents could
# overflow the decimal context in `check_free_changes`.
_MAX_EXPONENT = 12


def _given_value(value: int | str, limit: ChangeLimit | None) -> object:
    """An amount as `check_free_changes` takes it: a `Decimal` from the model's string. Anything
    else goes as written, for the check to name."""
    if limit is None or limit.kind is not InputKind.MONEY or not isinstance(value, str):
        return value
    try:
        euros = Decimal(value.strip())
    except InvalidOperation:
        return value
    if not euros.is_finite():
        return value
    if not euros.is_zero() and abs(euros.adjusted()) > _MAX_EXPONENT:
        return value
    return euros


def _given(
    changes: Sequence[ChangeArguments], limits: Mapping[str, ChangeLimit]
) -> list[dict[str, object]]:
    return [
        {
            "fact_key": change.fact_key,
            "mode": change.mode,
            "value": _given_value(change.value, limits.get(change.fact_key)),
            "first_month": change.first_month,
            "months": change.months,
        }
        for change in changes
    ]


def _covers(change: FreeChange, month: date) -> bool:
    offset = month_index(month) - month_index(change.first_month)
    return offset >= 0 and (change.months is None or offset < change.months)


def _current(inputs: MonthInputs, key: str) -> int:
    """What the month has of a key a change can add to: cents of an amount, or a count, as the
    engine adds to it (`engines.scenarios`)."""
    match key:
        case case_inputs.EARNED:
            kind, earner = IncomeKind.WAGES, Earner.APPLICANT
        case case_inputs.OTHERS_INCOME:
            kind, earner = IncomeKind.OTHER, Earner.OTHER_MEMBERS
        case case_inputs.RENT:
            return inputs.rent.value.cents
        case case_inputs.UTILITIES:
            return inputs.utilities.value.cents
        case case_inputs.ADULTS:
            return inputs.adults.value
        case case_inputs.CHILDREN:
            return inputs.children.value
        case _:
            raise ValueError(f"nothing is added to {key}")
    return sum(c.amount.cents for c in inputs.income if c.kind is kind and c.earner is earner)


def _added(value: FactValue) -> int:
    match value:
        case MoneyValue():
            return value.value.cents
        case IntegerValue():
            return value.value
    raise ValueError(f"a {value.type} isn't added to")


def check_added_values(
    changes: Sequence[FreeChange], baseline: Baseline, limits: Mapping[str, ChangeLimit]
) -> None:
    """Raise ChangeRefusal (on `value`) for an `add` change whose result, the baseline's value in
    a month it covers plus the addition, is outside the key's limit. `check_free_changes` checks
    the addition alone (task 11.2's review, L2); a month without inputs has nothing to add to."""
    for index, change in enumerate(changes):
        if change.mode is not ChangeMode.ADD:
            continue
        limit = limits[change.fact_key]
        if limit.minimum is None or limit.maximum is None:
            raise ValueError(f"{change.fact_key} has no limits to add within")
        scale = 100 if limit.kind is InputKind.MONEY else 1
        for month in baseline.months:
            if month.inputs is None or not _covers(change, month.month):
                continue
            result = _current(month.inputs, change.fact_key) + _added(change.value)
            if not limit.minimum * scale <= result <= limit.maximum * scale:
                raise ChangeRefusal(
                    index,
                    "value",
                    f"with the value it is added to, between {limit.minimum} and {limit.maximum}",
                )


async def _simulate_changes(ctx: ToolContext, args: SimulateArguments) -> ToolOutput:
    limits = free_change_limits(scenario_specs().values(), REFERENCE_TABLES)
    loaded = await _baseline(ctx)
    if loaded is None:
        return await error_output(ObjectNotFoundError.code)
    baseline, parameters = loaded
    try:
        changes = check_free_changes(_given(args.changes, limits), limits, baseline.current_month)
        check_added_values(changes, baseline, limits)
        result = run_changes(changes, baseline, parameters, REFERENCE_TABLES)
    except ChangeRefusal as refusal:
        return await _change_refused(refusal)
    simulation = ChangesSimulation(id=_simulation_id(ctx), changes=changes, result=result.to_json())
    return await _simulation_output(ctx, simulation, result)


class ParametersArguments(_Arguments):
    # The three benefits the engines compute (`engines.rules.assess.BENEFITS`, a test checks).
    benefit: Literal["yleistuki", "housing_allowance", "toimeentulotuki"]


async def _get_parameters(ctx: ToolContext, args: ParametersArguments) -> ToolOutput:
    # In force on the month's first day, as the rules pick a month's parameters; reviewed only.
    month = ctx.as_of.replace(day=1)
    async with ctx.services.session_factory() as session, session.begin():
        served = await CorpusRepository(session).reviewed_parameters(month)
    found = [(parameter_id(p), p) for p in served if p.name.startswith(f"{args.benefit}.")]
    # Corpus data and handles only, so public: redaction took names and handles in it for names.
    text = public_parameters(BenefitCode(args.benefit), month, found, ctx.handles)
    results = tuple(ToolParameter(id=id, parameter=parameter) for id, parameter in found)
    return ToolOutput(text=text, results=results)


class MunicipalityArguments(_Arguments):
    name: Annotated[str, StringConstraints(min_length=1, max_length=100)]


# A name's start may fit many municipalities (Kauha-): a handful is enough to pick from.
_MUNICIPALITIES_SHOWN: Final = 5


async def _find_municipality(ctx: ToolContext, args: MunicipalityArguments) -> ToolOutput:
    """The engine's own municipality numbers by Finnish name (L10, task 11.10a): an exact name
    first, else the names it starts. A number finds its own municipality (task Q.4: the case
    file holds the number), and each comes with its housing allowance group."""
    wanted = args.name.strip().casefold()
    table = REFERENCE_TABLES.municipalities
    groups = REFERENCE_TABLES.housing_allowance_groups
    if wanted.isascii() and wanted.isdigit():
        code = wanted.zfill(3)
        found = [code] if code in table else []
    else:
        exact = [code for code, m in table.items() if m.name_fi.casefold() == wanted]
        # A blank name starts every name: it finds none.
        starts = [code for code, m in table.items() if m.name_fi.casefold().startswith(wanted)]
        found = exact or (starts if wanted else [])
    data = {
        "municipalities": [
            {
                "municipality": code,
                "name": table[code].name_fi,
                "region": table[code].region_fi,
                # Åland's municipalities have none (D16).
                "housing_allowance_group": group.value if (group := groups.get(code)) else None,
            }
            for code in sorted(found)[:_MUNICIPALITIES_SHOWN]
        ]
    }
    # Statistics Finland's names, but `public_text` is only the corpus's and the prompts': redacted.
    return ToolOutput(text=await redacted(json.dumps(data, ensure_ascii=False)))


SCENARIO_TOOLS: tuple[Tool[Any], ...] = (
    Tool(
        "preview_scenario",
        "Compute a What if type of the catalog on the user's case file, as its form does: six "
        "months from the current month, each benefit on the baseline and in the scenario, the "
        "wages and the totals before tax, and the assumptions the rules made. Inputs by type: "
        "take_job: gross_monthly_pay (euros a month), work_time (part_time or full_time), "
        "start_month (YYYY-MM-01), duration (one_month, three_months, six_months or "
        "until_further_notice), replaces_current_job (true or false); job_ends: last_pay_month "
        "(YYYY-MM-01); move_or_rent_change: moves (true or false), from_month (YYYY-MM-01), rent "
        "and utilities (euros a month), municipality (a three-digit municipality number); "
        "household_change: from_month (YYYY-MM-01), adults and children (counts), "
        "others_income (the other members' gross income, euros a month). Money as a decimal "
        'string in euros, such as "1600.00". A refused input comes back named.',
        PreviewArguments,
        _preview_scenario,
    ),
    Tool(
        "simulate_changes",
        "Compute changes to the user's case file that no catalog type describes, or several "
        "together, over the same six months as preview_scenario. Each change: fact_key, one of "
        "income.earned_monthly_gross (the user's gross wages, euros a month), "
        "household.others_income_monthly_gross (the other members' gross income, euros a "
        "month), housing.rent_monthly and housing.utilities_monthly (euros a month), "
        "housing.municipality (a three-digit municipality number), household.adults and "
        "household.children (counts), situation.main (unemployed, part_time_work or "
        "full_time_work); mode: set (the default) or add (to the current amount or count); "
        'value: money as a decimal string in euros, such as "1600.00", a count or a code; '
        "first_month: YYYY-MM-01, one of the six months; months: how many, or none for until "
        "the last month shown. A refused change comes back with its position and field.",
        SimulateArguments,
        _simulate_changes,
    ),
    Tool(
        "get_parameters",
        "The reviewed parameters of a benefit in force this month (amounts, rates, day counts), "
        "each with its value, unit and source.",
        ParametersArguments,
        _get_parameters,
    ),
    Tool(
        "find_municipality",
        "A municipality's three-digit number, which preview_scenario and simulate_changes take, "
        "by its Finnish name (Helsinki, Vaasa, Turku), or a municipality by its number (the case "
        "file's housing.municipality); a name's start gives the municipalities it starts. Each "
        "comes with its housing allowance group, the group_N of the max_costs parameters.",
        MunicipalityArguments,
        _find_municipality,
    ),
)


# --- command tools -----------------------------------------------------------------------------


class CommandOutput(BaseModel):
    # `proposed`: recorded for the user to confirm, or already waiting in the inbox (deduped);
    # `done`: the change is made.
    outcome: str
    objects: list[ResultRef]
    replayed: bool


# The refusals a model can cause and explain; anything else fails the run.
_REFUSALS = (
    InvalidInputError,
    ObjectNotFoundError,
    TransitionNotAllowedError,
    NotImplementedYetError,
)


def command_tool(spec: CommandSpec[Any]) -> Tool[CommandInput]:
    """The tool for an agent-allowed command. Raises ValueError for a `forbidden` command or one
    without a description."""
    if spec.agent_mode is AgentMode.FORBIDDEN:
        raise ValueError(f"{spec.name} is forbidden to agents")
    description = COMMAND_DESCRIPTIONS.get(spec.name)
    if description is None:
        raise ValueError(f"{spec.name} has no tool description")

    async def run(ctx: ToolContext, input: CommandInput) -> ToolOutput:
        try:
            result = await dispatch(
                ctx.services,
                spec.name,
                input,
                actor=Actor.agent(ctx.agent),
                user_id=ctx.user_id,
                idempotency_key=ctx.idempotency_key,
                correlation_id=ctx.correlation_id,
            )
        except _REFUSALS as error:
            return await error_output(error.code)
        # From the result, not the agent mode: discard_draft runs an agent's own draft directly.
        outcome = "proposed" if recorded_proposal(spec, result) else "done"
        output = CommandOutput(
            outcome=outcome, objects=list(result.objects), replayed=result.replayed
        )
        objects = [ObjectRef(type=ref.type, id=ref.id) for ref in result.objects]
        return await case_output(ctx, output, objects)

    return Tool(spec.name, description, spec.input, run)


def command_tools(services: CommandServices) -> tuple[Tool[CommandInput], ...]:
    """A tool for every command an agent may call, in name order; never a `forbidden` one."""
    return tuple(
        command_tool(spec)
        for spec in services.registry
        if spec.agent_mode is not AgentMode.FORBIDDEN
    )
