"""The drafter: a draft's `drafted` fields written as verified claims (ADR-0025, task 7.14).

Fixed steps, not a tool loop, like the explainer: the code looks the sources up, so a legal claim
can only cite what the code retrieved.
1. The source decision through `get_decision` (redacted, ids as handles).
2. The sections its `legal_basis` names and the spec's required citations for its benefit, each
   through `get_section` as of the start of the decision's period (its decision date without a
   period, ADR-0024), each section version once. Repeals are left out.
3. One structured call (`draft_<type>` on the draft alias) writes each drafted field as claims.
   The instruction gives the letter's language and the words of the draft's choices; the user's
   own text fields are not sent (owner, 2026-11-05).
4. The verifier checks and judges every claim; only `supported` ones are kept. A required field
   left without a claim fails the run.

Model errors pass through; the worker job retries or records the failure.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from typing import Any, Final
from uuid import UUID

import structlog
from pydantic import BaseModel, ConfigDict, Field, create_model

from raindeer.agents.claims import CheckedClaim, ModelClaim, RunEvidence
from raindeer.agents.explainer import (
    LANGUAGE_NAMES,
    DecisionGoneError,
    ExplainerModels,
    corpus_language,
    legal_basis_sections,
)
from raindeer.agents.handles import Handles
from raindeer.agents.tools import (
    CORPUS_TOOLS,
    READ_TOOLS,
    DecisionArguments,
    SectionArguments,
    Tool,
    ToolContext,
    ToolOutput,
    redacted,
)
from raindeer.agents.verifier import ClaimOutcome, load_slot_sources, verify_claims
from raindeer.commands._draft_text import DRAFT_JOB, drafted_fields
from raindeer.commands._explanations import explained_as_of
from raindeer.commands._framework import CommandServices
from raindeer.domain.claims import ShownClaim
from raindeer.domain.drafts import DraftedField, DraftFieldKind, DraftType
from raindeer.domain.models import Decision, Draft
from raindeer.domain.statuses import DraftTextFailure
from raindeer.drafts.catalog import RECIPIENT, DraftSpec, draft_specs
from raindeer.llm.aliases import Alias
from raindeer.llm.errors import StructuredOutputError
from raindeer.llm.types import Message
from raindeer.prompts.registry import Prompt, load

logger = structlog.get_logger(__name__)

# Claims per drafted field at most: with three fields at most 18 judge calls per run.
MAX_CLAIMS: Final = 6
# The prompt of each type with drafted fields (`data_request` has none).
DRAFT_PROMPTS: Final[Mapping[DraftType, tuple[str, str]]] = {
    DraftType.APPEAL: ("draft_appeal", "v1"),
    DraftType.RECONSIDERATION_REQUEST: ("draft_reconsideration_request", "v1"),
    DraftType.CHANGE_REPORT: ("draft_change_report", "v1"),
}
# What the instruction says for a choice the user hasn't made yet.
NOT_CHOSEN: Final = "not chosen yet"
_TOOLS: Final[dict[str, Tool[Any]]] = {tool.name: tool for tool in (*READ_TOOLS, *CORPUS_TOOLS)}


@dataclass(frozen=True)
class Drafted:
    # Each drafted field with a kept claim; a field the verifier emptied is left out.
    fields: dict[str, DraftedField]
    # The judge's alias: what the stored citations name as their verifier.
    verifier_alias: Alias
    # One per written claim, in field order (tracing and the eval).
    outcomes: tuple[ClaimOutcome, ...]
    # What the run read: the agent eval checks the shown citations against it (task 7.16).
    evidence: RunEvidence


@dataclass(frozen=True)
class NotDrafted:
    reason: DraftTextFailure


@cache
def draft_prompt(draft_type: DraftType) -> Prompt:
    return load(*DRAFT_PROMPTS[draft_type])


@cache
def answer_model(draft_type: DraftType) -> type[BaseModel]:
    """The draft model's structured answer: a list of claims per drafted field of the spec."""
    spec = draft_specs()[draft_type]
    fields: dict[str, Any] = {
        f.name: (list[ModelClaim], Field(max_length=MAX_CLAIMS)) for f in drafted_fields(spec)
    }
    name = "".join(part.capitalize() for part in draft_type.value.split("_"))
    model: type[BaseModel] = create_model(
        f"Drafted{name}", __config__=ConfigDict(frozen=True, extra="forbid"), **fields
    )
    return model


def choice_words(spec: DraftSpec, draft: Draft) -> dict[str, str]:
    """Each choice field's words in the letter's language, as the instruction gives them."""
    words: dict[str, str] = {}
    for field in spec.fields:
        if field.kind is not DraftFieldKind.CHOICE or field.name == RECIPIENT:
            continue
        code = draft.fields.get(field.name)
        if not isinstance(code, str) or not code or field.codes is None:
            words[field.name] = NOT_CHOSEN
        else:
            words[field.name] = field.codes[code][draft.language]
    return words


async def draft_text(
    services: CommandServices,
    models: ExplainerModels,
    *,
    draft: Draft,
    spec: DraftSpec,
    decision: Decision,
    user_id: UUID,
    correlation_id: UUID,
) -> Drafted | NotDrafted:
    """Raises DecisionGoneError, and the model errors of the draft and judge calls."""
    as_of = explained_as_of(decision)
    if as_of is None:
        # A decision in force has a decision date (task 7.12); generate_draft_text checks it.
        raise ValueError("the source decision has no date to cite its sections on")
    ctx = ToolContext(
        services=services,
        embedder=models.embedder,
        reranker=models.reranker,
        agent=DRAFT_JOB,
        user_id=user_id,
        turn_id=draft.id,
        correlation_id=correlation_id,
        as_of=as_of,
        language=corpus_language(draft.language),
        handles=Handles(),
    )
    evidence = RunEvidence(as_of=as_of, language=ctx.language)
    subject = await _run(ctx, "get_decision", DecisionArguments(decision_id=decision.id))
    if subject.error is not None:
        raise DecisionGoneError(f"no decision {decision.id}")
    evidence.add(subject)
    keys = _section_keys(spec, decision)
    lookups = await _lookups(ctx, keys)
    for lookup in lookups:
        evidence.add(lookup)

    prompt = draft_prompt(spec.type)
    values = {"language": LANGUAGE_NAMES[draft.language], **choice_words(spec, draft)}
    system, instruction = prompt.render(
        **{name: value for name, value in values.items() if name in prompt.placeholders}
    )
    messages = [
        system,
        Message("user", await redacted(str(instruction.content))),
        Message("user", subject.text),
        *(Message("user", lookup.text) for lookup in lookups),
    ]
    output = answer_model(spec.type)
    try:
        result = await models.llm.structured(
            prompt.alias,
            messages,
            output,
            prompt.context(str(correlation_id)),
            temperature=prompt.temperature,
        )
    except StructuredOutputError:
        return NotDrafted(DraftTextFailure.INVALID_ANSWER)
    written: dict[str, list[ModelClaim]] = {
        f.name: list(getattr(result.output, f.name)) for f in drafted_fields(spec)
    }

    sources = await load_slot_sources(services, user_id, evidence, subject=decision.id)
    flat = [claim for claims in written.values() for claim in claims]
    verification = await verify_claims(
        models.llm, flat, evidence, ctx.handles, sources, correlation_id=str(correlation_id)
    )
    kept = iter(_kept_by_claim(verification.outcomes, verification.kept))
    fields: dict[str, DraftedField] = {}
    for name, claims in written.items():
        shown = [_shown(c) for c in (next(kept) for _ in claims) if c is not None]
        if shown:
            fields[name] = DraftedField(
                claims=tuple(shown), removed_claims=len(claims) - len(shown)
            )
    logger.info(
        "drafter.verified",
        draft_id=str(draft.id),
        correlation_id=str(correlation_id),
        written=len(flat),
        kept=len(verification.kept),
        sections=sum(len(lookup.passages) for lookup in lookups),
        # Sections asked for that served nothing new: a gap in the corpus, or a repeal.
        not_served=len(keys) - len(lookups),
    )
    if any(f.required and f.name not in fields for f in drafted_fields(spec)):
        return NotDrafted(DraftTextFailure.FIELD_REMOVED)
    return Drafted(fields, verification.alias, verification.outcomes, evidence)


def _section_keys(spec: DraftSpec, decision: Decision) -> list[tuple[str, str]]:
    """The sections the decision's legal basis names, then the spec's required citations for its
    benefit, each once."""
    keys: list[tuple[str, str]] = []
    for text in decision.legal_basis:
        keys.extend(legal_basis_sections(text))
    keys.extend((c.statute, c.section) for c in spec.citations_for(decision.benefit))
    return list(dict.fromkeys(keys))


async def _lookups(ctx: ToolContext, keys: Sequence[tuple[str, str]]) -> list[ToolOutput]:
    """Each section's lookup that served a section version not served before; repeals are said
    by the decision, not cited (ADR-0024)."""
    lookups: list[ToolOutput] = []
    seen: set[UUID] = set()
    for statute_id, key in keys:
        found = await _run(ctx, "get_section", SectionArguments(statute_id=statute_id, section=key))
        new = [p for p in found.passages if not p.repealed and p.section_version_id not in seen]
        if new:
            seen.update(p.section_version_id for p in new)
            lookups.append(found)
    return lookups


async def _run(ctx: ToolContext, name: str, arguments: BaseModel) -> ToolOutput:
    output: ToolOutput = await _TOOLS[name].run(ctx, arguments)
    return output


def _kept_by_claim(
    outcomes: Sequence[ClaimOutcome], kept: Sequence[CheckedClaim]
) -> list[CheckedClaim | None]:
    """The kept claims at their written positions, None where a claim was removed."""
    found = iter(kept)
    return [next(found) if outcome.kept else None for outcome in outcomes]


def _shown(claim: CheckedClaim) -> ShownClaim:
    return ShownClaim(claim=claim.claim, slots=claim.slots)
