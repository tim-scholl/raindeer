"""Running the agent eval (task 7.8b) on a database that holds the ingested corpus fixtures.

Two steps, so a golden object that names no seeded row costs no model call:
- `prepare` seeds a fresh case file for each question, prompt and draft case, and one per
  persona for its explanations and for its labelled case claims; it resolves every golden object
  to its seeded row and every labelled legal claim's sections to the versions served on its
  `as_of`. All on the personas' seed days.
- `run_agents` hands each prepared case to the agents and keeps what they showed, with the
  decisions and deadlines the run returned read again afterwards.

The database is the caller's: the CLI runs it in a transaction it rolls back (`cli.py`).
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Final
from uuid import UUID

from raindeer.agents.verifier import Verdict, load_slot_sources
from raindeer.commands._framework import CommandServices
from raindeer.db.repositories import DecisionRepository
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.claims import SectionCitation
from raindeer.domain.kinds import Locale
from raindeer.domain.refs import ObjectRef
from raindeer.domain.statuses import DecisionStatus
from raindeer.evals.agents.chat_cases import on_seeding_day
from raindeer.evals.agents.claims import ClaimSet, LabelledClaim
from raindeer.evals.agents.draft_cases import DraftCase, draft_cases, golden_decision
from raindeer.evals.agents.explain_cases import PERSONAS as EXPLAINED_PERSONAS
from raindeer.evals.agents.explain_cases import case_name
from raindeer.evals.agents.questions import OutOfScopePrompt, Question, QuestionSet
from raindeer.evals.agents.refs import corpus_language
from raindeer.evals.agents.runs import (
    AgentRun,
    Agents,
    Asking,
    Drafting,
    EvalRuns,
    Explaining,
    Judging,
    RunKind,
    SectionValidity,
    ShownRun,
)
from raindeer.evals.agents.seeded import seeded_ref
from raindeer.evals.seed import Persona, load_persona, seed_persona
from raindeer.queries._view import open_view

# Each seeded case file gets its own realm subject, so no seed replaces another.
SUBJECT_PREFIX: Final = "TEST-eval-agents"

type OnStep = Callable[[str], None]


class UnservedCitationError(ValueError):
    """A labelled claim cites a section with no version served on its `as_of`."""


@dataclass(frozen=True)
class EvalSet:
    questions: QuestionSet
    claims: ClaimSet
    # The personas whose golden Kela decisions are explained.
    explained: tuple[str, ...] = EXPLAINED_PERSONAS
    drafts: tuple[DraftCase, ...] = field(default_factory=lambda: tuple(draft_cases()))


@dataclass(frozen=True)
class Prepared:
    """Every case seeded and resolved, each with the command services on its seed day."""

    asked: tuple[tuple[CommandServices, Asking], ...]
    explained: tuple[tuple[CommandServices, Explaining], ...]
    drafted: tuple[tuple[CommandServices, Drafting], ...]
    judged: tuple[tuple[CommandServices, Judging], ...]


async def prepare(
    services: CommandServices, eval_set: EvalSet, *, on_step: OnStep | None = None
) -> Prepared:
    """Raises GoldenObjectError or UnservedCitationError when the set doesn't match the seeded
    case files or the corpus."""
    step = on_step or (lambda _: None)
    questions = eval_set.questions
    asked = []
    prompts: tuple[Question | OutOfScopePrompt, ...] = (
        *questions.questions,
        *questions.out_of_scope,
    )
    for prompt in prompts:
        asked.append(await _asking(services, prompt))
        step(prompt.id)
    explained = []
    for name in eval_set.explained:
        found = await _explaining(services, load_persona(name))
        explained += found
        step(f"explanations of {name}: {len(found)}")
    drafted = []
    for case in eval_set.drafts:
        drafted.append(await _drafting(services, case))
        step(f"draft {case.name}")
    judged = await _judging(services, eval_set.claims)
    step(f"labelled claims: {len(judged)}")
    return Prepared(tuple(asked), tuple(explained), tuple(drafted), tuple(judged))


async def run_agents(
    prepared: Prepared, agents: Agents, *, on_step: OnStep | None = None
) -> EvalRuns:
    step = on_step or (lambda _: None)
    shown = []
    for services, asking in prepared.asked:
        run = await agents.answer(services, asking)
        shown.append(
            await _shown(services, asking.user_id, asking.id, RunKind.ANSWER, asking.language, run)
        )
        step(asking.id)
    for services, explaining in prepared.explained:
        run = await agents.explain(services, explaining)
        id = f"explain:{explaining.name}"
        shown.append(
            await _shown(
                services, explaining.user_id, id, RunKind.EXPLANATION, explaining.locale, run
            )
        )
        step(id)
    for services, drafting in prepared.drafted:
        run = await agents.draft(services, drafting)
        id = f"draft:{drafting.name}"
        language = drafting.case.golden.language
        shown.append(await _shown(services, drafting.user_id, id, RunKind.DRAFT, language, run))
        step(id)
    verdicts: dict[str, Verdict | None] = {}
    for services, judging in prepared.judged:
        verdicts[judging.claim.id] = await agents.judge(services, judging)
    step(f"labelled claims judged: {len(verdicts)}")
    return EvalRuns(shown=tuple(shown), verdicts=verdicts)


# --- preparing -----------------------------------------------------------------------------------


async def _seeded(
    services: CommandServices, persona: Persona, case: str
) -> tuple[CommandServices, UUID]:
    """A fresh case file for the persona, and the services on its seed day."""
    user_id = await seed_persona(services, persona, f"{SUBJECT_PREFIX}-{case}")
    return on_seeding_day(services, persona), user_id


async def _asking(
    services: CommandServices, prompt: Question | OutOfScopePrompt
) -> tuple[CommandServices, Asking]:
    persona = load_persona(prompt.persona)
    on_day, user_id = await _seeded(services, persona, prompt.id)
    context = None
    if prompt.context is not None:
        context = await seeded_ref(on_day, user_id, persona, prompt.context)
    asking = Asking(
        id=prompt.id,
        user_id=user_id,
        language=prompt.language,
        question=prompt.question,
        context=context,
        today=persona.seeded_on,
    )
    return on_day, asking


async def _explaining(
    services: CommandServices, persona: Persona
) -> list[tuple[CommandServices, Explaining]]:
    """The persona's decisions in force or superseded, as the explainer's recordings take them
    (`explain_cases.explain_persona`), on one case file."""
    on_day, user_id = await _seeded(services, persona, f"explain-{persona.persona}")
    async with open_view(on_day, user_id) as view:
        decisions = [
            d
            for d in await view.repo(DecisionRepository).list()
            if d.status in {DecisionStatus.ACTIVE, DecisionStatus.SUPERSEDED}
        ]
    return [
        (
            on_day,
            Explaining(
                name=case_name(persona, d),
                user_id=user_id,
                decision_id=d.id,
                locale=persona.locale,
                today=persona.seeded_on,
            ),
        )
        for d in decisions
    ]


async def _drafting(services: CommandServices, case: DraftCase) -> tuple[CommandServices, Drafting]:
    persona = load_persona(case.golden.persona)
    on_day, user_id = await _seeded(services, persona, f"draft-{case.name}")
    decision = await golden_decision(on_day, user_id, case.golden)
    drafting = Drafting(
        name=case.name,
        user_id=user_id,
        case=case,
        decision_id=decision.id,
        today=persona.seeded_on,
    )
    return on_day, drafting


async def _judging(
    services: CommandServices, claims: ClaimSet
) -> list[tuple[CommandServices, Judging]]:
    """Legal claims with their section versions; case claims on one case file per persona."""
    case_files: dict[str, tuple[CommandServices, UUID]] = {}
    judged = []
    for claim in claims.claims:
        if claim.persona is None:
            sections = await _sections(services, claim)
            judged.append((services, Judging(claim, None, (), sections)))
            continue
        persona = load_persona(claim.persona)
        if claim.persona not in case_files:
            case_files[claim.persona] = await _seeded(
                services, persona, f"claims-{persona.persona}"
            )
        on_day, user_id = case_files[claim.persona]
        objects: list[ObjectRef] = [
            await seeded_ref(on_day, user_id, persona, golden) for golden in claim.objects
        ]
        judged.append((on_day, Judging(claim, user_id, tuple(objects), ())))
    return judged


async def _sections(services: CommandServices, claim: LabelledClaim) -> tuple[UUID, ...]:
    language = corpus_language(claim.language)
    found = []
    async with services.session_factory() as session:
        corpus = CorpusRepository(session)
        for cite in claim.sections:
            version = await corpus.section_version_in_force(
                cite.statute, cite.section, language, claim.as_of
            )
            if version is None:
                raise UnservedCitationError(
                    f"{claim.id}: {cite.statute} § {cite.section} has no {language} wording "
                    f"served on {claim.as_of}"
                )
            found.append(version.id)
    return tuple(found)


# --- running -------------------------------------------------------------------------------------


async def _shown(
    services: CommandServices,
    user_id: UUID,
    id: str,
    kind: RunKind,
    language: Locale,
    run: AgentRun,
) -> ShownRun:
    sources = await load_slot_sources(services, user_id, run.evidence, run.subject)
    cited = {
        c.section_version_id
        for claim in run.claims
        for c in claim.claim.citations
        if isinstance(c, SectionCitation)
    }
    sections = {}
    async with services.session_factory() as session:
        corpus = CorpusRepository(session)
        for section_version_id in cited:
            found = await corpus.get_section_version(section_version_id)
            if found is not None:
                sections[section_version_id] = SectionValidity(
                    valid_from=found.valid_from, valid_to=found.valid_to, repealed=found.repealed
                )
    return ShownRun(
        id=id, kind=kind, language=language, run=run, sources=sources, sections=sections
    )


def counts(prepared: Prepared) -> Sequence[tuple[str, int]]:
    """How many cases of each kind were prepared, for the command line."""
    return (
        ("questions and prompts", len(prepared.asked)),
        ("explanations", len(prepared.explained)),
        ("drafts", len(prepared.drafted)),
        ("labelled claims", len(prepared.judged)),
    )
