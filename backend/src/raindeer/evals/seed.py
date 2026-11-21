"""Seed a synthetic persona's case file from the golden documents, without a model (task 7.2).

`just seed <persona> --user <realm test user>` replaces that user's case file; the agent tests,
the agent eval and the phase 7 integration test call `seed_persona` on their own database.

Every write is a command, run as the upload route, the intake job, the user and the cross-check
job would run it:
- `delete_account` (user) if the subject has a case file, then `register_user` (system);
- `answer_onboarding` (user) with the persona's answers;
- per document, on its golden receipt date: the encrypted file stored and `register_document`
  (user), `start_document_intake` (system), then `record_extraction` with the golden extraction
  checked by intake's own validation on the PDF's text layer, or `fail_document` with the golden
  failure (system);
- on the persona's `seeded_on` day: `review_document` (user) confirming everything read, the
  cross-check each review asks for (`record_crosscheck`, system), and `track_deadline` (user)
  for every found deadline the persona doesn't leave untracked;
- with `benefits` (`just seed`, so the demo too): `recompute_benefits` (system) once, last, on
  `seeded_on`. The agents' tests, the agent eval and the phase 7 integration test seed without
  it, so every request they recorded stays the same (ADR-0028, D18); the recomputation jobs the
  commands ask for are dropped either way.

`just seed <persona> --user <user> --late` seeds the persona's late-stage file instead
(`evals/personas/late/`, task 9.8): the same steps, each document reviewed when it arrived, then
deadlines tracked, done or dismissed, drafts made and moved on, What if scenarios saved, each on
its own day, and the benefits recomputed last (`seed_late_stage`).

`just seed <persona> --user <user> --study-aid` records the persona's study grant months
(`evals/personas/study_aid/`, task 12.5) on top of the seeded file, through `record_study_aid`,
and recomputes the benefits again (`seed_study_aid`). Only the demo and the phase 12 flow test
do: the persona's own file, which the agents' eval seeds, stays as it is (phase 12, R2).

The seed runs on its own clock and job queue: the commands carry the persona's dates, and the
intake jobs `register_document` asks for are dropped instead of reaching a worker that would
call the models.
"""

import argparse
import asyncio
import base64
import json
import os
import sys
import urllib.parse
import urllib.request
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, time
from functools import partial
from pathlib import Path
from typing import Any, Final, Literal, Self
from urllib.error import HTTPError, URLError
from uuid import UUID

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from raindeer.commands._benefits import RECOMPUTE_TASK
from raindeer.commands._crosscheck import CROSSCHECK_TASK
from raindeer.commands._framework import (
    Actor,
    CommandServices,
    InMemoryJobQueue,
    dispatch,
)
from raindeer.commands._intake import INTAKE_JOB, INTAKE_TASK
from raindeer.commands.answer_onboarding import OnboardingAnswer
from raindeer.config import Settings, get_settings
from raindeer.db.engine import create_engine, create_session_factory
from raindeer.db.repositories import (
    DeadlineRepository,
    DecisionRepository,
    FindingRepository,
    UserRepository,
)
from raindeer.domain.drafts import DraftType
from raindeer.domain.extraction import EXTRACTION_MODELS
from raindeer.domain.findings import FindingKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import DocumentType, Locale, ScenarioType
from raindeer.domain.lifecycles import DRAFT_LIFECYCLE
from raindeer.domain.models import Decision
from raindeer.domain.statuses import (
    DeadlineStatus,
    DecisionStatus,
    DocumentStatus,
    DraftStatus,
    FactStatus,
    FindingStatus,
)
from raindeer.domain.values import Money
from raindeer.evals.documents.golden import GoldenDocument, load_golden
from raindeer.evals.documents.paths import FIXTURES_DIR, GOLDEN_DIR, REPO_DIR
from raindeer.intake.catalog import document_specs
from raindeer.intake.extract import collapsed, extract_prompt, model_text
from raindeer.intake.parsing import parse
from raindeer.intake.validation import validate_extraction
from raindeer.log import configure_logging
from raindeer.queries._view import load_data_key, open_view
from raindeer.queries.documents import load_document
from raindeer.security.crypto import FileCipher, file_hash
from raindeer.security.keys import EnvKeyProvider
from raindeer.storage.s3 import S3DocumentStore
from raindeer.worker.tasks import run_crosscheck, run_recompute_benefits

PERSONAS_DIR: Final = REPO_DIR / "evals" / "personas"
PERSONAS: Final = ("aleksi", "sanna", "jari", "mikael", "iida")
# Personas with a case file after months of use, for the demo's third stage (task 9.8).
LATE_STAGE_DIR: Final = PERSONAS_DIR / "late"
LATE_STAGE: Final = ("aleksi",)
# Personas with study grant months to record on top of the seeded file, for the demo's fifth
# account and the phase 12 flow test (task 12.5).
STUDY_AID_DIR: Final = PERSONAS_DIR / "study_aid"
STUDY_AID: Final = ("iida",)
# The time of day every seeded command runs at, as in the phase 3 flow test.
SEED_TIME: Final = time(9)
# The system actor's name on `register_user`: a seeded case file says so in its events.
SEED_ACTOR: Final = "seed"
# The dev realm's password-grant client, as `just token` (infra/keycloak/dev_token.py).
DEV_CLIENT_ID: Final = "raindeer-dev"


class PersonaError(ValueError):
    pass


class Persona(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # AGENTS.md rule 5: the file is marked as test data.
    test: Literal[True]
    persona: str
    locale: Locale
    seeded_on: date
    onboarding: tuple[OnboardingAnswer, ...]
    # Golden document ids in the order they arrived.
    documents: tuple[str, ...]
    # Kela letters whose found deadline stays proposed.
    untracked_deadlines: tuple[str, ...]

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if len(set(self.documents)) != len(self.documents):
            raise ValueError("a document is listed twice")
        unknown = set(self.untracked_deadlines) - set(self.documents)
        if unknown:
            raise ValueError(f"untracked_deadlines not in documents: {', '.join(sorted(unknown))}")
        return self


class DeadlineSteps(BaseModel):
    """What the user did with a Kela letter's found deadline, and when."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tracked: date | None = None
    done: date | None = None
    dismissed: date | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.done is not None and self.dismissed is not None:
            raise ValueError("a deadline is done or dismissed, not both")
        if self.done is not None and (self.tracked is None or self.done < self.tracked):
            raise ValueError("done needs tracked, on or before it")
        if self.tracked is None and self.dismissed is None:
            raise ValueError("a deadline is tracked or dismissed")
        if self.tracked and self.dismissed and self.dismissed < self.tracked:
            raise ValueError("dismissed before it was tracked")
        return self

    def first(self) -> date:
        return min(d for d in (self.tracked, self.dismissed) if d is not None)


class ScenarioStep(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    saved_on: date
    type: ScenarioType
    # As the What if form sends them; `save_scenario` checks them against the type's spec.
    inputs: dict[str, Any]


class DraftStatusStep(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    status: DraftStatus
    day: date


class FindingStep(BaseModel):
    """Every open finding of a kind, accepted or dismissed by the user on one day."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: FindingKind
    accepted: date | None = None
    dismissed: date | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.accepted is None) == (self.dismissed is None):
            raise ValueError("a finding is accepted or dismissed, one of them")
        return self

    @property
    def day(self) -> date:
        day = self.accepted or self.dismissed
        assert day is not None
        return day


class DraftSteps(BaseModel):
    """A draft, from a Kela letter's decision row or from nothing, its fields and its status
    moves."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    # None: the appeal by the decision's appeal route, as `create_draft` decides.
    type: DraftType | None = None
    # The Kela letter; `period_start` picks its decision row when it has several. None for a
    # type whose spec takes no source (a data request).
    source: str | None = None
    period_start: date | None = None
    created_on: date
    fields: dict[str, str] = {}
    statuses: tuple[DraftStatusStep, ...] = ()

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.source is None and (self.type is None or self.period_start is not None):
            raise ValueError("an appeal or a decision row needs its source letter")
        status, day = DraftStatus.DRAFTING, self.created_on
        for step in self.statuses:
            if step.status is DraftStatus.DISCARDED:
                raise ValueError("discarded isn't a status step (discard_draft)")
            if not DRAFT_LIFECYCLE.can_transition(status, step.status):
                raise ValueError(f"a draft can't move from {status} to {step.status}")
            if step.day < day:
                raise ValueError("status steps out of order")
            status, day = step.status, step.day
        return self


class LateStage(Persona):
    """A persona's case file after months of use (task 9.8): each document reviewed when it
    arrived (or on its `reviewed` day), deadlines handled, scenarios saved and drafts made, every
    step on its own day up to `seeded_on`."""

    reviewed: dict[str, date] = {}
    deadlines: dict[str, DeadlineSteps] = {}
    findings: tuple[FindingStep, ...] = ()
    scenarios: tuple[ScenarioStep, ...] = ()
    drafts: tuple[DraftSteps, ...] = ()

    @model_validator(mode="after")
    def _late_consistent(self) -> Self:
        listed = set(self.documents)
        for field, ids in (("reviewed", self.reviewed), ("deadlines", self.deadlines)):
            unknown = set(ids) - listed
            if unknown:
                raise ValueError(f"{field} not in documents: {', '.join(sorted(unknown))}")
        unknown = {d.source for d in self.drafts if d.source is not None} - listed
        if unknown:
            raise ValueError(f"draft sources not in documents: {', '.join(sorted(unknown))}")
        both = set(self.untracked_deadlines) & set(self.deadlines)
        if both:
            raise ValueError(f"untracked and handled: {', '.join(sorted(both))}")
        last = max(self.step_days(), default=self.seeded_on)
        if last > self.seeded_on:
            raise ValueError(f"a step on {last} comes after seeded_on")
        return self

    def review_day(self, document: GoldenDocument) -> date:
        return self.reviewed.get(document.id, document.received)

    def step_days(self) -> list[date]:
        days = list(self.reviewed.values())
        for steps in self.deadlines.values():
            days += [d for d in (steps.tracked, steps.done, steps.dismissed) if d is not None]
        days += [s.saved_on for s in self.scenarios]
        days += [f.day for f in self.findings]
        for draft in self.drafts:
            days += [draft.created_on, *(s.day for s in draft.statuses)]
        return days


class StudyAidMonths(BaseModel):
    """The months of study grant (grant and housing supplement together) a persona records on
    `recorded_on`, in one `amount` a month (phase 12 task 12.5, D13)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    # AGENTS.md rule 5: the file is marked as test data.
    test: Literal[True]
    persona: str
    recorded_on: date
    year: int
    amount: Money
    # The first day of each month with aid.
    months: tuple[date, ...]

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if not self.months:
            raise ValueError("no months")
        if len(set(self.months)) != len(self.months):
            raise ValueError("a month is listed twice")
        if any(m.day != 1 or m.year != self.year for m in self.months):
            raise ValueError("a month is the first day of a month in the year")
        if self.amount <= Money.zero():
            raise ValueError("the amount is above zero")
        return self


def load_persona(name: str, directory: Path = PERSONAS_DIR) -> Persona:
    """The persona's file, checked against the golden documents."""
    path = directory / f"{name}.yaml"
    persona = _read(Persona, path)
    if persona.persona != name:
        raise PersonaError(f"{path}: persona {persona.persona!r} doesn't match the file name")
    _check_documents(path, persona, load_golden(GOLDEN_DIR))
    return persona


def load_late_stage(name: str, directory: Path = LATE_STAGE_DIR) -> LateStage:
    """The persona's late-stage file, checked against the golden documents."""
    path = directory / f"{name}.yaml"
    late = _read(LateStage, path)
    if late.persona != name:
        raise PersonaError(f"{path}: persona {late.persona!r} doesn't match the file name")
    golden = load_golden(GOLDEN_DIR)
    _check_documents(path, late, golden)
    _check_late_stage(path, late, golden)
    return late


def load_study_aid(name: str, directory: Path = STUDY_AID_DIR) -> StudyAidMonths:
    """The persona's study grant months, checked against the persona's own file: they are
    recorded after it was seeded."""
    path = directory / f"{name}.yaml"
    aid = _read(StudyAidMonths, path)
    if aid.persona != name:
        raise PersonaError(f"{path}: persona {aid.persona!r} doesn't match the file name")
    persona = load_persona(name)
    if aid.recorded_on < persona.seeded_on:
        raise PersonaError(f"{path}: recorded_on comes before the persona's seeded_on")
    return aid


def _read[P: BaseModel](model: type[P], path: Path) -> P:
    try:
        return model.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (OSError, yaml.YAMLError) as error:
        raise PersonaError(f"{path}: cannot read ({type(error).__name__})") from None
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in e['loc'])}: {e['msg']}"
            for e in error.errors(include_url=False, include_context=False)
        )
        raise PersonaError(f"{path}: {problems}") from None


def _check_documents(path: Path, persona: Persona, golden: Mapping[str, GoldenDocument]) -> None:
    for document_id in persona.documents:
        document = golden.get(document_id)
        if document is None:
            raise PersonaError(f"{path}: no golden document {document_id!r}")
        if document.persona != persona.persona:
            raise PersonaError(f"{path}: {document_id} belongs to another persona")
    received = [golden[d].received for d in persona.documents]
    if received != sorted(received):
        raise PersonaError(f"{path}: documents are not in arrival order")
    if received and persona.seeded_on <= received[-1]:
        raise PersonaError(f"{path}: seeded_on must come after the last document's receipt")
    for document_id in persona.untracked_deadlines:
        if golden[document_id].type is not DocumentType.KELA_DECISION:
            raise PersonaError(f"{path}: untracked deadline {document_id} isn't a Kela letter")


def _check_late_stage(path: Path, late: LateStage, golden: Mapping[str, GoldenDocument]) -> None:
    # The user registers on the first document's day; nothing can happen before it.
    first = golden[late.documents[0]].received if late.documents else late.seeded_on
    if min(late.step_days(), default=first) < first:
        raise PersonaError(f"{path}: a step comes before the first document's receipt ({first})")
    for document_id, day in late.reviewed.items():
        if golden[document_id].expected_failure is not None:
            raise PersonaError(f"{path}: {document_id} fails intake, so it isn't reviewed")
        if day < golden[document_id].received:
            raise PersonaError(f"{path}: {document_id} reviewed before its receipt")
    letters = [(d, steps.first()) for d, steps in late.deadlines.items()]
    letters += [(d.source, d.created_on) for d in late.drafts if d.source is not None]
    for document_id, day in letters:
        if golden[document_id].type is not DocumentType.KELA_DECISION:
            raise PersonaError(f"{path}: {document_id} isn't a Kela letter")
        if day < late.review_day(golden[document_id]):
            raise PersonaError(f"{path}: a step on {document_id} before its receipt and review")


# --- Seeding ----------------------------------------------------------------------------------


class _SeedClock:
    """The system time until the seed moves it to a persona's date."""

    def __init__(self) -> None:
        self.value: datetime | None = None

    def set(self, day: date) -> None:
        self.value = datetime.combine(day, SEED_TIME, UTC)

    def now(self) -> datetime:
        return self.value or datetime.now(UTC)


class _Seeding:
    def __init__(self, services: CommandServices) -> None:
        self.clock = _SeedClock()
        self.jobs = InMemoryJobQueue()
        self.services = replace(services, clock=self.clock, jobs=self.jobs)

    async def run(
        self, name: str, input: Mapping[str, Any], actor: Actor, user_id: UUID | None
    ) -> Any:
        return await dispatch(
            self.services, name, input, actor=actor, user_id=user_id, idempotency_key=new_id()
        )

    async def run_jobs(self) -> None:
        """Run the queued cross-checks as the worker would; intake is the seed's own work, and
        benefits are recomputed once at the end, if at all."""
        while self.jobs.jobs:
            job = self.jobs.jobs.pop(0)
            if job.task == CROSSCHECK_TASK:
                await run_crosscheck(self.services, UUID(job.args["user_id"]))
            elif job.task not in (INTAKE_TASK, RECOMPUTE_TASK):
                raise RuntimeError(f"the seed can't run job {job.task}")


async def seed_persona(
    services: CommandServices, persona: Persona, keycloak_sub: str, *, benefits: bool = False
) -> UUID:
    """Replace the subject's case file with the persona's; returns the new user's id.
    `benefits`: recompute the benefits on `seeded_on` (module docstring)."""
    golden = load_golden(GOLDEN_DIR)
    documents = [golden[d] for d in persona.documents]
    seeding = _Seeding(services)
    await _reset(seeding, keycloak_sub)

    seeding.clock.set(documents[0].received if documents else persona.seeded_on)
    user_id = await _register(seeding, persona, keycloak_sub)

    loaded: dict[UUID, GoldenDocument] = {}
    for document in documents:
        seeding.clock.set(document.received)
        loaded[await _load_document(seeding, user_id, document)] = document
        await seeding.run_jobs()

    seeding.clock.set(persona.seeded_on)
    for document_id, document in loaded.items():
        if document.expected_failure is None:
            await _review(seeding, user_id, document_id)
            await seeding.run_jobs()
    await _track_deadlines(seeding, user_id, persona, loaded)
    if benefits:
        await run_recompute_benefits(seeding.services, user_id)
    return user_id


async def _register(seeding: _Seeding, persona: Persona, keycloak_sub: str) -> UUID:
    """`register_user` and the persona's onboarding answers, on the seed clock's day."""
    result = await seeding.run(
        "register_user",
        {"keycloak_sub": keycloak_sub, "locale": persona.locale.value},
        Actor.system(SEED_ACTOR),
        None,
    )
    user_id: UUID = result.objects[0].id
    if persona.onboarding:
        answers = [a.model_dump(mode="json") for a in persona.onboarding]
        await seeding.run("answer_onboarding", {"answers": answers}, Actor.user(user_id), user_id)
    return user_id


# The order of a late-stage file's steps on one day.
_LOAD, _REVIEW, _FINDING, _DEADLINE, _DRAFT, _DRAFT_STATUS, _DONE, _SCENARIO = range(8)

type _Step = tuple[date, int, Callable[[], Awaitable[None]]]


async def seed_late_stage(services: CommandServices, late: LateStage, keycloak_sub: str) -> UUID:
    """Replace the subject's case file with the persona's after months of use (task 9.8): the
    late-stage file's steps in day order, each on its own day, then the benefits recomputed on
    `seeded_on`. Returns the new user's id."""
    golden = load_golden(GOLDEN_DIR)
    documents = [golden[d] for d in late.documents]
    seeding = _Seeding(services)
    await _reset(seeding, keycloak_sub)
    seeding.clock.set(documents[0].received if documents else late.seeded_on)
    user_id = await _register(seeding, late, keycloak_sub)

    stage = _LateStageSeeding(seeding, user_id)
    steps: list[_Step] = []
    for document in documents:
        steps.append((document.received, _LOAD, partial(stage.load, document)))
        if document.expected_failure is None:
            steps.append((late.review_day(document), _REVIEW, partial(stage.review, document.id)))
    for finding in late.findings:
        steps.append((finding.day, _FINDING, partial(stage.answer_findings, finding)))
    for letter, handled in late.deadlines.items():
        steps += stage.deadline_steps(letter, handled)
    for draft in late.drafts:
        steps += stage.draft_steps(draft)
    for scenario in late.scenarios:
        steps.append((scenario.saved_on, _SCENARIO, partial(stage.save_scenario, scenario)))

    # A stable sort: steps of one day and kind keep the file's order.
    for day, _, step in sorted(steps, key=lambda s: (s[0], s[1])):
        seeding.clock.set(day)
        await step()
        await seeding.run_jobs()
    await stage.check_deadlines(late)
    seeding.clock.set(late.seeded_on)
    await run_recompute_benefits(seeding.services, user_id)
    return user_id


async def seed_study_aid(services: CommandServices, aid: StudyAidMonths, keycloak_sub: str) -> UUID:
    """Record the persona's study grant months on `recorded_on` for the subject's seeded case
    file, as the user would (`record_study_aid`), then recompute the benefits on that day, which
    settles the income limit finding. Returns the user's id."""
    seeding = _Seeding(services)
    async with services.session_factory() as session:
        user = await UserRepository(session).get_by_keycloak_sub(keycloak_sub)
    if user is None:
        raise RuntimeError(f"no case file to record the study grant in for {aid.persona}")
    seeding.clock.set(aid.recorded_on)
    amount = aid.amount.model_dump(mode="json")
    months = [{"month": month.isoformat(), "amount": amount} for month in aid.months]
    await seeding.run(
        "record_study_aid", {"year": aid.year, "months": months}, Actor.user(user.id), user.id
    )
    await seeding.run_jobs()
    await run_recompute_benefits(seeding.services, user.id)
    return user.id


class _LateStageSeeding:
    """The late-stage steps as the user, the upload route and intake would run them."""

    def __init__(self, seeding: _Seeding, user_id: UUID) -> None:
        self.seeding = seeding
        self.user_id = user_id
        self.user = Actor.user(user_id)
        # Golden id to stored document id, as the documents arrive.
        self.documents: dict[str, UUID] = {}

    async def run(self, name: str, input: Mapping[str, Any]) -> Any:
        return await self.seeding.run(name, input, self.user, self.user_id)

    async def load(self, document: GoldenDocument) -> None:
        self.documents[document.id] = await _load_document(self.seeding, self.user_id, document)

    async def review(self, letter: str) -> None:
        await _review(self.seeding, self.user_id, self.documents[letter])

    def deadline_steps(self, letter: str, handled: DeadlineSteps) -> list[_Step]:
        steps: list[_Step] = []
        if handled.tracked is not None:
            track = partial(self.deadline, letter, "track_deadline", DeadlineStatus.PROPOSED)
            steps.append((handled.tracked, _DEADLINE, track))
        if handled.done is not None:
            done = partial(self.deadline, letter, "complete_deadline", DeadlineStatus.TRACKED)
            steps.append((handled.done, _DONE, done))
        if handled.dismissed is not None:
            was = DeadlineStatus.PROPOSED if handled.tracked is None else DeadlineStatus.TRACKED
            dismiss = partial(self.deadline, letter, "dismiss_deadline", was)
            steps.append((handled.dismissed, _DEADLINE, dismiss))
        return steps

    async def deadline(self, letter: str, command: str, status: DeadlineStatus) -> None:
        decisions = await self._decisions(letter)
        async with open_view(self.seeding.services, self.user_id) as view:
            found = await view.repo(DeadlineRepository).list(status=status)
        ids = [d.id for d in found if d.source_decision_id in {x.id for x in decisions}]
        if len(ids) != 1:
            raise RuntimeError(f"{len(ids)} {status} deadlines found for {letter}, not one")
        await self.run(command, {"deadline_id": str(ids[0])})

    async def answer_findings(self, step: FindingStep) -> None:
        async with open_view(self.seeding.services, self.user_id) as view:
            found = await view.repo(FindingRepository).list()
        open_ = [f.id for f in found if f.kind is step.kind and f.status is FindingStatus.NEW]
        if not open_:
            raise RuntimeError(f"no open {step.kind} finding on {step.day}")
        command = "accept_finding" if step.accepted else "dismiss_finding"
        for finding_id in open_:
            await self.run(command, {"finding_id": str(finding_id)})

    async def check_deadlines(self, late: LateStage) -> None:
        """Every deadline found is handled by the file or left untracked on purpose."""
        async with open_view(self.seeding.services, self.user_id) as view:
            decisions = {d.id: d.document_id for d in await view.repo(DecisionRepository).list()}
            found = await view.repo(DeadlineRepository).list(status=DeadlineStatus.PROPOSED)
        letters = {stored: letter for letter, stored in self.documents.items()}
        for deadline in found:
            if deadline.source_decision_id is None:
                raise RuntimeError(f"deadline {deadline.id} was found without a decision")
            letter = letters[decisions[deadline.source_decision_id]]
            if letter not in late.untracked_deadlines:
                raise RuntimeError(f"a deadline found for {letter} the file doesn't handle")

    def draft_steps(self, draft: DraftSteps) -> list[_Step]:
        created: dict[str, UUID] = {}
        steps: list[_Step] = [
            (draft.created_on, _DRAFT, partial(self.create_draft, draft, created))
        ]
        for move in draft.statuses:
            advance = partial(self.advance_draft, created, move.status)
            steps.append((move.day, _DRAFT_STATUS, advance))
        return steps

    async def create_draft(self, draft: DraftSteps, created: dict[str, UUID]) -> None:
        input: dict[str, Any] = {}
        if draft.source is not None:
            decision = await self._decision_row(draft.source, draft.period_start)
            input["source_object"] = {"type": "decision", "id": str(decision)}
        if draft.type is not None:
            input["type"] = draft.type.value
        result = await self.run("create_draft", input)
        created["id"] = result.objects[0].id
        if draft.fields:
            fields = {"draft_id": str(created["id"]), "fields": dict(draft.fields)}
            await self.run("update_draft_fields", fields)

    async def advance_draft(self, created: dict[str, UUID], status: DraftStatus) -> None:
        moved = {"draft_id": str(created["id"]), "status": status.value}
        await self.run("advance_draft_status", moved)

    async def save_scenario(self, scenario: ScenarioStep) -> None:
        inputs = {name: _json_value(value) for name, value in scenario.inputs.items()}
        await self.run("save_scenario", {"type": scenario.type.value, "inputs": inputs})

    async def _decisions(self, letter: str) -> list[Decision]:
        document_id = self.documents[letter]
        async with open_view(self.seeding.services, self.user_id) as view:
            return [
                d
                for d in await view.repo(DecisionRepository).list()
                if d.document_id == document_id
            ]

    async def _decision_row(self, letter: str, period_start: date | None) -> UUID:
        rows = await self._decisions(letter)
        if period_start is not None:
            rows = [d for d in rows if d.period is not None and d.period.start == period_start]
        if len(rows) != 1:
            raise RuntimeError(f"{len(rows)} decision rows of {letter} match, not one")
        return rows[0].id


def _json_value(value: Any) -> Any:
    """A YAML value as the What if form sends it: a month as its ISO date."""
    return value.isoformat() if isinstance(value, date) else value


async def _reset(seeding: _Seeding, keycloak_sub: str) -> None:
    async with seeding.services.session_factory() as session:
        existing = await UserRepository(session).get_by_keycloak_sub(keycloak_sub)
    if existing is not None:
        user = Actor.user(existing.id)
        await seeding.run("delete_account", {"confirm": True}, user, existing.id)


async def _load_document(seeding: _Seeding, user_id: UUID, document: GoldenDocument) -> UUID:
    """Upload and intake of the document's born-digital PDF; returns its id."""
    data = (FIXTURES_DIR / document.renderings.pdf).read_bytes()
    parsed = await asyncio.to_thread(parse, data, "application/pdf")
    services = seeding.services
    async with services.session_factory() as session:
        key = await load_data_key(session, services.key_provider, user_id)
    document_id = new_id()
    # As the upload route stores it: encrypted under the document id, a keyed hash in the row.
    await services.document_store.put(
        user_id, document_id, FileCipher(key, user_id).encrypt(document_id, data)
    )
    registered = {
        "document_id": str(document_id),
        "sha256": file_hash(key, data),
        "mime": "application/pdf",
        "pages": len(parsed.pages),
    }
    await seeding.run("register_document", registered, Actor.user(user_id), user_id)

    intake = Actor.system(INTAKE_JOB)
    started = {"document_id": str(document_id)}
    await seeding.run("start_document_intake", started, intake, user_id)
    if document.expected_failure is not None:
        failure = {
            "document_id": str(document_id),
            "reason": document.expected_failure.value,
            "document_type": None if document.type is None else document.type.value,
        }
        await seeding.run("fail_document", failure, intake, user_id)
    else:
        pages = [page.text for page in parsed.pages]
        extraction = _extraction_input(document, model_text(pages))
        await seeding.run(
            "record_extraction", {"document_id": str(document_id), **extraction}, intake, user_id
        )
    return document_id


def _extraction_input(document: GoldenDocument, text: str) -> dict[str, Any]:
    """The golden extraction as intake records a correct model answer: validated on the text
    the model is sent, its failed fields null with their issues (`intake.extract`)."""
    if document.type is None or document.extraction is None:
        raise PersonaError(f"{document.id} has no golden extraction")
    model = collapsed(EXTRACTION_MODELS[document.type].model_validate(document.extraction))
    checked = validate_extraction(document_specs()[document.type], model, text, document.received)
    prompt = extract_prompt(document.type)
    return {
        "document_type": document.type.value,
        "payload": checked.payload.model_dump(mode="json"),
        "issues": [
            {"field": path, "reason": reason.value}
            for path, reasons in checked.needs_review().items()
            for reason in reasons
        ],
        "model_alias": prompt.alias.value,
        "prompt_version": f"{prompt.name}/{prompt.version}",
        "parse_path": "text_layer",
    }


async def _review(seeding: _Seeding, user_id: UUID, document_id: UUID) -> None:
    """Confirm everything read and skip every missing value: the user agrees with the reading."""
    async with open_view(seeding.services, user_id) as view:
        detail = await load_document(view, document_id)
    if detail.document.status is not DocumentStatus.EXTRACTED:
        raise RuntimeError(f"document {document_id} is {detail.document.status}, not extracted")
    review = {
        "document_id": str(document_id),
        "facts": [
            {"fact_id": str(f.id), "action": "confirm"}
            for f in detail.facts
            if f.status is FactStatus.PROPOSED
        ],
        "missing": [{"key": m.key, "field": m.field, "value": None} for m in detail.missing_values],
        "decisions": [
            {"decision_id": str(d.id), "action": "confirm"}
            for d in detail.decisions
            if d.status is DecisionStatus.PROPOSED
        ],
    }
    await seeding.run("review_document", review, Actor.user(user_id), user_id)


async def _track_deadlines(
    seeding: _Seeding, user_id: UUID, persona: Persona, loaded: Mapping[UUID, GoldenDocument]
) -> None:
    async with open_view(seeding.services, user_id) as view:
        decisions = {d.id: d.document_id for d in await view.repo(DecisionRepository).list()}
        found = await view.repo(DeadlineRepository).list(status=DeadlineStatus.PROPOSED)
    letters: dict[UUID, str] = {}
    for deadline in found:
        if deadline.source_decision_id is None:
            raise RuntimeError(f"deadline {deadline.id} was found without a decision")
        letters[deadline.id] = loaded[decisions[deadline.source_decision_id]].id
    missing = set(persona.untracked_deadlines) - set(letters.values())
    if missing:
        raise RuntimeError(f"no deadline found for {', '.join(sorted(missing))}")
    for deadline_id, letter in letters.items():
        if letter not in persona.untracked_deadlines:
            track = {"deadline_id": str(deadline_id)}
            await seeding.run("track_deadline", track, Actor.user(user_id), user_id)


# --- Command line -----------------------------------------------------------------------------


def realm_subject(settings: Settings, username: str) -> str:
    """The Keycloak subject of a dev realm test user, from a password-grant token.

    The token comes straight from the issuer, so its payload is read unverified.
    """
    token = realm_token(settings, username)
    payload = token.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    return str(claims["sub"])


def realm_token(settings: Settings, username: str) -> str:
    """An access token of a dev realm test user, by the password grant.

    Dev realm only: the password is KEYCLOAK_TEST_USER_PASSWORD (`infra/compose/.env`) and is
    never printed, nor is the token.
    """
    password = os.environ.get("KEYCLOAK_TEST_USER_PASSWORD")
    if not password:
        raise PersonaError("KEYCLOAK_TEST_USER_PASSWORD is not set (infra/compose/.env)")
    if settings.oidc_issuer is None:
        raise PersonaError("RAINDEER_OIDC_ISSUER is not set")
    form = {
        "grant_type": "password",
        "client_id": DEV_CLIENT_ID,
        "username": username,
        "password": password,
    }
    request = urllib.request.Request(
        f"{settings.oidc_issuer}/protocol/openid-connect/token",
        data=urllib.parse.urlencode(form).encode(),
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return str(json.load(response)["access_token"])
    except HTTPError as error:
        raise PersonaError(f"Keycloak refused the token request: HTTP {error.code}") from None
    except URLError:
        raise PersonaError("Keycloak is not reachable; run `just up`") from None


def persona_for(name: str, *, late: bool = False, locale: Locale | None = None) -> Persona:
    """The persona's file, or its late-stage file (task 9.8), in `locale` if given: the demo
    shows a Finnish persona in English (task 9.8)."""
    persona: Persona = load_late_stage(name) if late else load_persona(name)
    return persona if locale is None else persona.model_copy(update={"locale": locale})


async def seed_dev(
    name: str,
    username: str,
    *,
    late: bool = False,
    locale: Locale | None = None,
    study_aid: bool = False,
) -> UUID:
    """Seed a dev realm test user with the persona's file, or its late-stage file (task 9.8);
    with `study_aid`, the persona's study grant months on top of it (task 12.5)."""
    settings = get_settings()
    persona = persona_for(name, late=late, locale=locale)
    aid = load_study_aid(name) if study_aid else None
    sub = realm_subject(settings, username)
    engine = create_engine(settings)
    store = S3DocumentStore.from_settings(settings)
    services = CommandServices(
        session_factory=create_session_factory(engine),
        key_provider=EnvKeyProvider.from_settings(settings),
        document_store=store,
        # The seed swaps in its own queue; nothing reaches the worker.
        jobs=InMemoryJobQueue(),
    )
    try:
        if isinstance(persona, LateStage):
            return await seed_late_stage(services, persona, sub)
        user_id = await seed_persona(services, persona, sub, benefits=True)
        if aid is not None:
            await seed_study_aid(services, aid, sub)
        return user_id
    finally:
        store.close()
        await engine.dispose()


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="just seed", description="Replace a dev realm test user's case file with a persona's."
    )
    parser.add_argument("persona", choices=PERSONAS)
    parser.add_argument("--user", required=True, help="dev realm test user, e.g. aino.testi")
    parser.add_argument(
        "--late",
        action="store_true",
        help=f"the persona's file after months of use ({', '.join(LATE_STAGE)}; task 9.8)",
    )
    parser.add_argument(
        "--study-aid",
        action="store_true",
        help=f"also record the persona's study grant months ({', '.join(STUDY_AID)}; task 12.5)",
    )
    parser.add_argument(
        "--locale", choices=[locale.value for locale in Locale], help="instead of the persona's"
    )
    args = parser.parse_args(argv)
    if args.late and args.persona not in LATE_STAGE:
        parser.error(f"no late-stage file for {args.persona}")
    if args.study_aid and (args.late or args.persona not in STUDY_AID):
        parser.error(f"no study grant months for {args.persona}, or the late-stage file is asked")
    try:
        locale = None if args.locale is None else Locale(args.locale)
        user_id = asyncio.run(
            seed_dev(
                args.persona, args.user, late=args.late, locale=locale, study_aid=args.study_aid
            )
        )
    except PersonaError as error:
        print(f"seed: {error}", file=sys.stderr)
        return 1
    stage = " (late stage)" if args.late else " (with study grant months)" if args.study_aid else ""
    print(f"seeded {args.persona}{stage} for {args.user} (user {user_id})")
    return 0


if __name__ == "__main__":
    configure_logging("WARNING")
    sys.exit(main(sys.argv[1:]))
