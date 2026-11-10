"""record_extraction: what intake read from a document, ready for review (system only, ADR-0016).

One transaction, from `parsing` only:
- the extraction: payload (fields that failed validation are null), alias, prompt version, parse
  path and the field issues (paths and reason codes, no values);
- proposed facts for what passed (`intake.facts`), with the document as their source;
- for a Kela decision, one proposed decision per period row (`intake.decisions`);
- one `document_review` finding, and the document `extracted` with its type.

Anything still proposed from an earlier extraction of the document is dismissed first, so the
review only sees this one's values (task 3.12 notes). The current lifecycle can't produce one:
a document fails before anything is recorded, and only then can it be retried.
"""

from collections.abc import Sequence
from dataclasses import fields
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, Field, JsonValue, StringConstraints, ValidationError

from raindeer.commands._case import lock_case_file, touched_at
from raindeer.commands._facts import dismiss, fact_ref, request_recomputation
from raindeer.commands._findings import add_system_finding, finding_ref, resolve_finding
from raindeer.commands._framework import CommandContext, CommandInput, InvalidInputError, command
from raindeer.commands._intake import document_ref, load_document
from raindeer.db.repositories import (
    DecisionRepository,
    DocumentRepository,
    ExtractionRepository,
    FactRepository,
    FindingRepository,
)
from raindeer.domain.actors import ActorKind
from raindeer.domain.extraction import EXTRACTION_MODELS, EXTRACTION_SCHEMA_VERSION
from raindeer.domain.extraction.kela_decision import KelaDecisionExtraction
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.findings import DocumentReviewPayload, FindingKind, Severity
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import DocumentType, ParsePath
from raindeer.domain.lifecycles import DECISION_LIFECYCLE, DOCUMENT_LIFECYCLE, InvalidTransition
from raindeer.domain.models import Decision, Document, Extraction, Fact, FieldIssue, RoleAlias
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import (
    DecisionStatus,
    DocumentStatus,
    ExtractionStatus,
    FactStatus,
    FindingStatus,
)
from raindeer.intake.catalog import document_specs
from raindeer.intake.decisions import proposed_decisions
from raindeer.intake.facts import FactPlan, plan_stored

_NAME = "record_extraction"
# The prompt's name and version, as in `prompts/<name>/<version>.yaml`.
PromptVersion = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*/v[0-9]+$")]


class RecordExtraction(CommandInput):
    document_id: UUID
    document_type: DocumentType
    # The type's extraction model in JSON form; checked against the model by the handler.
    payload: dict[str, JsonValue]
    issues: Annotated[tuple[FieldIssue, ...], Field(max_length=1000)] = ()
    model_alias: RoleAlias
    prompt_version: PromptVersion
    parse_path: ParsePath


@command(_NAME, input=RecordExtraction, actors={ActorKind.SYSTEM})
async def record_extraction(ctx: CommandContext, input: RecordExtraction) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    document = await load_document(ctx, input.document_id)
    if document.status is not DocumentStatus.PARSING:
        raise InvalidTransition(DOCUMENT_LIFECYCLE.name, document.status, DocumentStatus.EXTRACTED)
    payload = _checked_payload(input)

    refs = await _withdraw_earlier(ctx, document)
    extraction = _extraction(ctx, input, payload)
    await ExtractionRepository(ctx.session, ctx.cipher).add(extraction)
    refs.append(
        ResultRef(type=ObjectType.EXTRACTION, id=extraction.id, status=extraction.status.value)
    )

    plan = plan_stored(extraction, document_specs())
    facts = await _propose_facts(ctx, document, plan)
    decisions: list[Decision] = []
    if isinstance(payload, KelaDecisionExtraction):
        decisions = await _propose_decisions(ctx, document, payload)
    refs += [fact_ref(fact) for fact in facts]
    refs += [_decision_ref(decision) for decision in decisions]

    about = ObjectRef(type=ObjectType.DOCUMENT, id=document.id)
    review = DocumentReviewPayload(
        document=about,
        document_type=input.document_type,
        values_to_check=len(facts) + len(decisions),
        values_missing=len(plan.missing),
    )
    # Attention: nothing read from the document counts until the user has checked it.
    finding = await add_system_finding(ctx, review, Severity.ATTENTION, (about,))
    if finding is not None:
        refs.append(finding_ref(finding))

    extracted = document.evolve(
        status=DOCUMENT_LIFECYCLE.transition(document.status, DocumentStatus.EXTRACTED),
        type=input.document_type,
        updated_at=touched_at(ctx, document),
    )
    await DocumentRepository(ctx.session, ctx.cipher).update(extracted)
    refs.append(document_ref(extracted))
    # Like every command changing what was read from the case file (ADR-0028); the job counts
    # only what is confirmed or active.
    request_recomputation(ctx)
    return refs


def _checked_payload(input: RecordExtraction) -> BaseModel:
    """The payload as its type's model; errors name locations and types, never values."""
    model = EXTRACTION_MODELS.get(input.document_type)
    if model is None:
        raise InvalidInputError(_NAME, [{"loc": ["document_type"], "type": "not_extracted"}])
    try:
        return model.model_validate(input.payload)
    except ValidationError as error:
        errors = [
            {"loc": ["payload", *e["loc"]], "type": e["type"]}
            for e in error.errors(include_url=False, include_context=False, include_input=False)
        ]
        # `from None`: the original error's message quotes the payload.
        raise InvalidInputError(_NAME, errors) from None


def _extraction(ctx: CommandContext, input: RecordExtraction, payload: BaseModel) -> Extraction:
    return Extraction(
        id=new_id(),
        user_id=ctx.user_id,
        origin_event_id=ctx.event_id,
        created_at=ctx.now,
        updated_at=ctx.now,
        document_id=input.document_id,
        schema_type=input.document_type.value,
        schema_version=EXTRACTION_SCHEMA_VERSION,
        payload=payload.model_dump(mode="json"),
        model_alias=input.model_alias,
        prompt_version=input.prompt_version,
        parse_path=input.parse_path,
        validation_errors=input.issues,
        status=ExtractionStatus.RECORDED,
    )


async def _propose_facts(ctx: CommandContext, document: Document, plan: FactPlan) -> list[Fact]:
    repository = FactRepository(ctx.session, ctx.cipher)
    facts = []
    for proposed in plan.proposed:
        fact = Fact(
            id=new_id(),
            user_id=ctx.user_id,
            origin_event_id=ctx.event_id,
            created_at=ctx.now,
            updated_at=ctx.now,
            key=proposed.key,
            value=proposed.value,
            valid_from=proposed.valid_from,
            valid_to=proposed.valid_to,
            status=FactStatus.PROPOSED,
            source_type=ProvenanceKind.DOCUMENT,
            source_id=document.id,
        )
        await repository.add(fact)
        facts.append(fact)
    return facts


async def _propose_decisions(
    ctx: CommandContext, document: Document, payload: KelaDecisionExtraction
) -> list[Decision]:
    repository = DecisionRepository(ctx.session, ctx.cipher)
    decisions = []
    for row in proposed_decisions(payload):
        values: dict[str, Any] = {f.name: getattr(row, f.name) for f in fields(row)}
        decision = Decision(
            id=new_id(),
            user_id=ctx.user_id,
            origin_event_id=ctx.event_id,
            created_at=ctx.now,
            updated_at=ctx.now,
            document_id=document.id,
            status=DecisionStatus.PROPOSED,
            **values,
        )
        await repository.add(decision)
        decisions.append(decision)
    return decisions


async def _withdraw_earlier(ctx: CommandContext, document: Document) -> list[ResultRef]:
    """Dismiss what an earlier extraction of this document left for the review."""
    refs: list[ResultRef] = []
    facts = FactRepository(ctx.session, ctx.cipher)
    for fact in await facts.list_proposed_from_document_for_update(document.id):
        refs += await dismiss(ctx, fact)
    decisions = DecisionRepository(ctx.session, ctx.cipher)
    for decision in await decisions.list_proposed_for_document_for_update(document.id):
        dismissed = decision.evolve(
            status=DECISION_LIFECYCLE.transition(decision.status, DecisionStatus.DISMISSED),
            updated_at=touched_at(ctx, decision),
        )
        await decisions.update(dismissed)
        refs.append(_decision_ref(dismissed))
    about = ObjectRef(type=ObjectType.DOCUMENT, id=document.id)
    findings = FindingRepository(ctx.session, ctx.cipher)
    for finding in await findings.list_new_about_for_update(about):
        if finding.kind is FindingKind.DOCUMENT_REVIEW:
            withdrawn = await resolve_finding(ctx, finding, FindingStatus.DISMISSED)
            refs.append(finding_ref(withdrawn))
    return refs


def _decision_ref(decision: Decision) -> ResultRef:
    return ResultRef(type=ObjectType.DECISION, id=decision.id, status=decision.status.value)
