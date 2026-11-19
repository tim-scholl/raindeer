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
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, time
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
from raindeer.db.repositories import DeadlineRepository, DecisionRepository, UserRepository
from raindeer.domain.extraction import EXTRACTION_MODELS
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import DocumentType, Locale
from raindeer.domain.statuses import DeadlineStatus, DecisionStatus, DocumentStatus, FactStatus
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


def load_persona(name: str, directory: Path = PERSONAS_DIR) -> Persona:
    """The persona's file, checked against the golden documents."""
    path = directory / f"{name}.yaml"
    try:
        persona = Persona.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (OSError, yaml.YAMLError) as error:
        raise PersonaError(f"{path}: cannot read ({type(error).__name__})") from None
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in e['loc'])}: {e['msg']}"
            for e in error.errors(include_url=False, include_context=False)
        )
        raise PersonaError(f"{path}: {problems}") from None
    if persona.persona != name:
        raise PersonaError(f"{path}: persona {persona.persona!r} doesn't match the file name")
    _check_documents(path, persona, load_golden(GOLDEN_DIR))
    return persona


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
    result = await seeding.run(
        "register_user",
        {"keycloak_sub": keycloak_sub, "locale": persona.locale.value},
        Actor.system(SEED_ACTOR),
        None,
    )
    user_id: UUID = result.objects[0].id
    user = Actor.user(user_id)
    if persona.onboarding:
        answers = [a.model_dump(mode="json") for a in persona.onboarding]
        await seeding.run("answer_onboarding", {"answers": answers}, user, user_id)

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


async def _seed_dev(name: str, username: str) -> UUID:
    settings = get_settings()
    persona = load_persona(name)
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
        return await seed_persona(services, persona, sub, benefits=True)
    finally:
        store.close()
        await engine.dispose()


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="just seed", description="Replace a dev realm test user's case file with a persona's."
    )
    parser.add_argument("persona", choices=PERSONAS)
    parser.add_argument("--user", required=True, help="dev realm test user, e.g. aino.testi")
    args = parser.parse_args(argv)
    try:
        user_id = asyncio.run(_seed_dev(args.persona, args.user))
    except PersonaError as error:
        print(f"seed: {error}", file=sys.stderr)
        return 1
    print(f"seeded {args.persona} for {args.user} (user {user_id})")
    return 0


if __name__ == "__main__":
    configure_logging("WARNING")
    sys.exit(main(sys.argv[1:]))
