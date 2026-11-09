"""The explainer: a decision explained in four modes of verified claims (ADR-0024, task 7.12).

Fixed steps, not a tool loop: the code looks the sources up, so a legal claim can only cite what
the code retrieved.
1. The decision through `get_decision`, as the chat agent reads it (redacted, ids as handles).
2. Its `legal_basis` strings through the reference parser, each section through `get_section`
   as of the explanation's `as_of`. A string none of whose sections is served on that day (not
   in the corpus, not covered, repealed) is unresolved: the view says so, nothing cites it.
3. When no string resolved, `search_corpus` with the decision's benefit tag, the strings as the
   query (Aleksi's yleistuki letter names its act in a way the parser leaves unresolved).
4. One structured call (`explain_decision` on the explain alias) writes the four modes as claims.
5. The verifier checks and judges every claim; only `supported` ones are kept. Without its
   headline the explanation is not explained.

Model errors pass through; the worker job retries or records the failure.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from functools import cache
from typing import Any, Final
from uuid import UUID

import structlog
from pydantic import BaseModel, ConfigDict, Field

from raindeer.agents.claims import CheckedClaim, ModelClaim, RunEvidence
from raindeer.agents.handles import Handles
from raindeer.agents.tools import (
    CORPUS_TOOLS,
    READ_TOOLS,
    DecisionArguments,
    SearchArguments,
    SectionArguments,
    Tool,
    ToolContext,
    ToolOutput,
    redacted,
)
from raindeer.agents.verifier import ClaimOutcome, load_slot_sources, verify_claims
from raindeer.commands._explanations import EXPLAIN_JOB, EXPLAIN_PROMPT
from raindeer.commands._framework import CommandServices
from raindeer.commands.corpus.embed_chunks import Embedder
from raindeer.corpus.references import parse_references
from raindeer.corpus.tools import Reranker
from raindeer.domain.claims import ShownClaim
from raindeer.domain.corpus import BenefitTag, Language
from raindeer.domain.explanations import (
    MAX_LEGAL_BASIS_LENGTH,
    MAX_UNRESOLVED,
    ExplainedMode,
    ExplanationContent,
)
from raindeer.domain.kinds import BenefitCode, Locale
from raindeer.domain.models import Decision
from raindeer.domain.statuses import ExplanationFailure
from raindeer.llm.aliases import Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.errors import StructuredOutputError
from raindeer.llm.types import Message
from raindeer.prompts.registry import Prompt, load

logger = structlog.get_logger(__name__)

# Claims per mode at most: with the headline, at most 19 judge calls per explanation.
MAX_CLAIMS: Final = 6
# The language the claims are written in, as the prompt names it.
LANGUAGE_NAMES: Final = {Locale.FI: "Finnish", Locale.SV: "Swedish", Locale.EN: "English"}
_TOOLS: Final[dict[str, Tool[Any]]] = {tool.name: tool for tool in (*READ_TOOLS, *CORPUS_TOOLS)}


class ModelExplanation(BaseModel):
    """The explain model's structured answer."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    headline: ModelClaim
    plain_language: list[ModelClaim] = Field(max_length=MAX_CLAIMS)
    easy_language: list[ModelClaim] = Field(max_length=MAX_CLAIMS)
    legal_detail: list[ModelClaim] = Field(max_length=MAX_CLAIMS)


class DecisionGoneError(LookupError):
    """The decision is no longer the user's (the account was deleted meanwhile)."""


@dataclass(frozen=True)
class ExplainerModels:
    llm: LlmClient
    # The search fallback's query embedding and reranking.
    embedder: Embedder
    reranker: Reranker


@dataclass(frozen=True)
class Explained:
    content: ExplanationContent
    # The judge's alias: what the stored citations name as their verifier.
    verifier_alias: Alias
    # One per written claim, the headline first (tracing and the eval).
    outcomes: tuple[ClaimOutcome, ...]
    # What the run read: the agent eval checks the shown citations against it (task 7.16).
    evidence: RunEvidence


@dataclass(frozen=True)
class NotExplained:
    reason: ExplanationFailure


@cache
def explain_prompt() -> Prompt:
    return load(*EXPLAIN_PROMPT)


def corpus_language(locale: Locale) -> Language:
    """Swedish wording for Swedish, else Finnish: an English explanation cites the Finnish
    wording (ADR-0024)."""
    return Language.SWE if locale is Locale.SV else Language.FIN


async def explain(
    services: CommandServices,
    models: ExplainerModels,
    *,
    decision: Decision,
    locale: Locale,
    as_of: date,
    user_id: UUID,
    explanation_id: UUID,
    correlation_id: UUID,
) -> Explained | NotExplained:
    """Raises DecisionGoneError, and the model errors of the explain and judge calls."""
    ctx = ToolContext(
        services=services,
        embedder=models.embedder,
        reranker=models.reranker,
        agent=EXPLAIN_JOB,
        user_id=user_id,
        turn_id=explanation_id,
        correlation_id=correlation_id,
        as_of=as_of,
        language=corpus_language(locale),
        handles=Handles(),
    )
    evidence = RunEvidence(as_of=as_of, language=ctx.language)
    subject = await _run(ctx, "get_decision", DecisionArguments(decision_id=decision.id))
    if subject.error is not None:
        raise DecisionGoneError(f"no decision {decision.id}")
    evidence.add(subject)
    lookups, unresolved = await _legal_basis(ctx, decision.legal_basis)
    if not any(lookup.passages for lookup in lookups):
        lookups += await _search(ctx, decision)
    for lookup in lookups:
        evidence.add(lookup)

    prompt = explain_prompt()
    system, instruction = prompt.render(language=LANGUAGE_NAMES[locale])
    messages = [
        system,
        Message("user", await redacted(str(instruction.content))),
        Message("user", subject.text),
        *(Message("user", lookup.text) for lookup in lookups),
    ]
    try:
        result = await models.llm.structured(
            prompt.alias,
            messages,
            ModelExplanation,
            prompt.context(str(correlation_id)),
            temperature=prompt.temperature,
        )
    except StructuredOutputError:
        return NotExplained(ExplanationFailure.INVALID_ANSWER)
    answer = result.output

    sources = await load_slot_sources(services, user_id, evidence, subject=decision.id)
    modes = (answer.plain_language, answer.easy_language, answer.legal_detail)
    written = [answer.headline, *(claim for mode in modes for claim in mode)]
    verification = await verify_claims(
        models.llm,
        written,
        evidence,
        ctx.handles,
        sources,
        correlation_id=str(correlation_id),
    )
    kept = _kept_by_claim(verification.outcomes, verification.kept)
    logger.info(
        "explainer.verified",
        explanation_id=str(explanation_id),
        correlation_id=str(correlation_id),
        written=len(written),
        kept=len(verification.kept),
        unresolved_legal_basis=len(unresolved),
    )
    headline = kept[0]
    if headline is None:
        return NotExplained(ExplanationFailure.HEADLINE_REMOVED)
    rest = iter(kept[1:])
    explained = [_mode([next(rest) for _ in mode]) for mode in modes]
    content = ExplanationContent(
        headline=_shown(headline),
        plain_language=explained[0],
        easy_language=explained[1],
        legal_detail=explained[2],
        unresolved_legal_basis=_shown_strings(unresolved),
    )
    return Explained(content, verification.alias, verification.outcomes, evidence)


async def _run(ctx: ToolContext, name: str, arguments: BaseModel) -> ToolOutput:
    output: ToolOutput = await _TOOLS[name].run(ctx, arguments)
    return output


async def _legal_basis(
    ctx: ToolContext, legal_basis: Sequence[str]
) -> tuple[list[ToolOutput], list[str]]:
    """Each string's sections served on the run's `as_of`, once each, and the strings none of
    whose sections is served."""
    lookups: list[ToolOutput] = []
    seen: set[UUID] = set()
    unresolved: list[str] = []
    for text in legal_basis:
        served = False
        for statute_id, key in legal_basis_sections(text):
            found = await _run(
                ctx, "get_section", SectionArguments(statute_id=statute_id, section=key)
            )
            # A repeal is returned as a passage, but it is said, not cited (ADR-0024).
            passages = [p for p in found.passages if not p.repealed]
            if not passages:
                continue
            served = True
            new = [p for p in passages if p.section_version_id not in seen]
            if new:
                seen.update(p.section_version_id for p in new)
                lookups.append(found)
        if not served:
            unresolved.append(text)
    return lookups, unresolved


def legal_basis_sections(text: str) -> list[tuple[str, str]]:
    """The sections a `legal_basis` string names, in Finnish or else in Swedish: a decision
    doesn't record its letter's language, and one wording resolves where the other doesn't."""
    for language in (Language.FIN, Language.SWE):
        parsed = parse_references([text], language=language, statute_id=None)
        found = [(t.statute_id, t.section_key) for t in parsed.targets if t.section_key]
        if found:
            return found
    return []


async def _search(ctx: ToolContext, decision: Decision) -> list[ToolOutput]:
    """The fallback when no legal basis string resolved: the benefit's statutes searched with
    the strings as the query; nothing for a benefit outside the corpus or no strings."""
    if decision.benefit is None or decision.benefit is BenefitCode.OTHER:
        return []
    if not decision.legal_basis:
        return []
    query = "; ".join(decision.legal_basis)[:500]
    arguments = SearchArguments(query=query, benefit=BenefitTag(decision.benefit.value))
    return [await _run(ctx, "search_corpus", arguments)]


def _shown_strings(unresolved: Sequence[str]) -> tuple[str, ...]:
    """The unresolved strings as the content holds them: an extracted string has no length limit,
    so an empty one is left out and a long one cut."""
    kept = [text.strip()[:MAX_LEGAL_BASIS_LENGTH] for text in unresolved if text.strip()]
    return tuple(kept[:MAX_UNRESOLVED])


def _kept_by_claim(
    outcomes: Sequence[ClaimOutcome], kept: Sequence[CheckedClaim]
) -> list[CheckedClaim | None]:
    """The kept claims at their written positions, None where a claim was removed."""
    found = iter(kept)
    return [next(found) if outcome.kept else None for outcome in outcomes]


def _shown(claim: CheckedClaim) -> ShownClaim:
    return ShownClaim(claim=claim.claim, slots=claim.slots)


def _mode(claims: Sequence[CheckedClaim | None]) -> ExplainedMode:
    shown = tuple(_shown(c) for c in claims if c is not None)
    return ExplainedMode(claims=shown, removed_claims=len(claims) - len(shown))
