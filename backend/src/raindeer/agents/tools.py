"""The agents' tool registry (ADR-0023, task 7.6).

Each tool is a typed function with a Pydantic argument model and a description:
- read tools over the view queries and the corpus tools. Each opens its own short read
  transaction, so none is held across the model call that follows;
- command tools, one per command an agent may call. Each runs through the dispatcher as
  `Actor.agent(<name>)` under the command's agent mode: `propose` records a proposal the user
  confirms, `direct` runs. A `forbidden` command is never a tool.

A tool's result reaches the model as typed text: case-file data redacted (in a worker thread),
corpus text public. Ids in it are the run's handles (`agents/handles.py`).
"""

import asyncio
import json
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Final
from uuid import UUID, uuid5

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from raindeer.agents.handles import Handles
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
from raindeer.commands.corpus.embed_chunks import Embedder
from raindeer.corpus import tools as corpus_tools
from raindeer.corpus.tools import (
    AgentCorpusResult,
    Passage,
    PassageLinks,
    PassageSearch,
    Reranker,
    Unserved,
    public_result,
)
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.corpus import BenefitTag, Language, StatuteId
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.llm.types import ToolSpec
from raindeer.queries._items import FactItem, fact_item, open_facts
from raindeer.queries._view import ViewContext, ViewNotFoundError, open_view
from raindeer.queries.benefits import load_benefit_cards
from raindeer.queries.decisions import load_decision
from raindeer.queries.documents import load_document
from raindeer.queries.drafts import load_draft, load_drafts
from raindeer.queries.timeline import load_timeline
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
class ToolOutput:
    text: ToolText = field(repr=False)
    # The case-file objects the call returned, for the chat stream's object cards.
    objects: tuple[ObjectRef, ...] = ()
    # A fixed code when the call was refused (`not_found`, `invalid_transition`, ...).
    error: str | None = None
    # The section versions a corpus tool returned: what a `legal` claim may cite (ADR-0024).
    passages: tuple[Passage, ...] = ()


@dataclass(frozen=True)
class Tool[A: BaseModel]:
    name: str
    description: str
    arguments: type[A]
    run: Callable[[ToolContext, A], Awaitable[ToolOutput]]

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(name=self.name, description=self.description, parameters=self.arguments)


# View fields the agents aren't shown: `FactItem.periodic` is for the file screen (task 10.6) and
# the timeline's `events` for the timeline screen (task 10.7); every recorded agent request
# predates them, so leaving them out keeps those requests the same.
_FACTS_NOT_SHOWN: Final = {"facts": {"__all__": {"periodic"}}}
_TIMELINE_NOT_SHOWN: Final = {"events": True}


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
    return await case_output(ctx, found, [ObjectRef(type=ObjectType.DRAFT, id=found.id)])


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
