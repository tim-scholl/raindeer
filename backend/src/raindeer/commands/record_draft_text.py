"""record_draft_text: the drafter's outcome for one draft (system only, task 7.14, ADR-0025).

From `preparing` only, once. `ready`: the kept claims of every drafted field, the field's text
rendered from them (slot values and section labels in the letter's language), the body rendered
again, and each claim's section citations stored as `verified` with the verifier's alias, owned
by the draft; the earlier run's claims and citations are replaced. Claims past a field's limit
are left out and counted as removed; a required drafted field left without a claim fails the run
(`field_removed`), as does a draft submitted or discarded meanwhile (`draft_closed`): either keeps
the fields as they were. `failed`: the reason; the fields and an earlier run's claims stay. A
ready draft returns to `drafting`, as after any edit.
"""

from collections.abc import Sequence
from typing import Annotated, Self
from uuid import UUID

from pydantic import Field, model_validator

from raindeer.commands._case import touched_at
from raindeer.commands._claims import store_citations
from raindeer.commands._draft_text import (
    draft_owner,
    drafted_fields,
    drop_drafted,
    section_labels,
    stored_citation_ids,
)
from raindeer.commands._drafts import body_of, draft_ref, load_draft, source_decision
from raindeer.commands._framework import (
    CommandContext,
    CommandInput,
    InvalidInputError,
    command,
)
from raindeer.db.repositories import DraftRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.claims import VerifiedText
from raindeer.domain.drafts import DraftedField, DraftedText
from raindeer.domain.findings import Identifier
from raindeer.domain.lifecycles import DRAFT_LIFECYCLE, DRAFT_TEXT_LIFECYCLE
from raindeer.domain.models import Draft
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import DraftStatus, DraftTextFailure, DraftTextStatus
from raindeer.drafts.catalog import DraftSpec, draft_specs
from raindeer.drafts.drafted import SectionLabel, field_text, fitting
from raindeer.llm.aliases import Alias

_NAME = "record_draft_text"
_OPEN = frozenset({DraftStatus.DRAFTING, DraftStatus.READY})


class RecordDraftText(CommandInput):
    draft_id: UUID
    # Ready: the kept claims per drafted field, and the verifier that kept them.
    fields: Annotated[dict[Identifier, DraftedField], Field(max_length=50)] | None = None
    verifier_alias: Alias | None = None
    # Failed: why.
    failure_reason: DraftTextFailure | None = None

    @model_validator(mode="after")
    def _fields_or_reason(self) -> Self:
        ready = self.fields is not None
        if ready == (self.failure_reason is not None):
            raise ValueError("give the fields or a failure reason")
        if ready != (self.verifier_alias is not None):
            raise ValueError("the fields come with their verifier's alias, and only they")
        return self


def _refused(loc: list[str], type: str) -> InvalidInputError:
    return InvalidInputError(_NAME, [{"loc": loc, "type": type}])


@command(_NAME, input=RecordDraftText, actors={ActorKind.SYSTEM})
async def record_draft_text(ctx: CommandContext, input: RecordDraftText) -> Sequence[ResultRef]:
    draft = await load_draft(ctx, input.draft_id)
    # Checked before anything is stored: an outcome is recorded once.
    target = DraftTextStatus.FAILED if input.fields is None else DraftTextStatus.READY
    DRAFT_TEXT_LIFECYCLE.transition(draft.text_status, target)
    if input.fields is None or input.verifier_alias is None:
        assert input.failure_reason is not None
        return [await _failed(ctx, draft, input.failure_reason)]
    if draft.status not in _OPEN:
        return [await _failed(ctx, draft, DraftTextFailure.DRAFT_CLOSED)]
    spec = draft_specs().get(draft.type)
    if spec is None:
        raise _refused(["draft_id"], "no_spec")
    _check_fields(spec, input.fields)
    labels = await section_labels(ctx, (c for f in input.fields.values() for c in f.claims))
    kept = _fitted(spec, draft, input.fields, labels)
    if kept is None:
        return [await _failed(ctx, draft, DraftTextFailure.FIELD_REMOVED)]
    stored = await _with_citations(ctx, draft, kept, input.verifier_alias)
    texts = {f.name: "" for f in drafted_fields(spec)}
    texts |= {name: field_text(f.claims, labels, draft.language) for name, f in stored.items()}
    status = draft.status
    if status is DraftStatus.READY:
        status = DRAFT_LIFECYCLE.transition(status, DraftStatus.DRAFTING)
    recorded = draft.evolve(
        fields={**draft.fields, **texts},
        status=status,
        text_status=DraftTextStatus.READY,
        text_failure_reason=None,
        drafted=DraftedText(fields=stored),
        updated_at=touched_at(ctx, draft),
    )
    recorded = recorded.evolve(body=body_of(spec, recorded, await source_decision(ctx, draft)))
    await DraftRepository(ctx.session, ctx.cipher).update(recorded)
    return [draft_ref(recorded)]


async def _failed(ctx: CommandContext, draft: Draft, reason: DraftTextFailure) -> ResultRef:
    failed = draft.evolve(
        text_status=DraftTextStatus.FAILED,
        text_failure_reason=reason,
        updated_at=touched_at(ctx, draft),
    )
    await DraftRepository(ctx.session, ctx.cipher).update(failed)
    return draft_ref(failed)


def _check_fields(spec: DraftSpec, fields: dict[str, DraftedField]) -> None:
    drafted = {f.name: f for f in drafted_fields(spec)}
    if set(fields) - set(drafted):
        # Located at `fields` only: a name the spec doesn't draft is whatever was sent.
        raise _refused(["fields"], "not_drafted")
    missing = [name for name, f in drafted.items() if f.required and name not in fields]
    if missing:
        raise InvalidInputError(
            _NAME, [{"loc": ["fields", name], "type": "missing"} for name in missing]
        )
    if stored_citation_ids(c for f in fields.values() for c in f.claims):
        raise _refused(["fields"], "citations_stored")


def _fitted(
    spec: DraftSpec,
    draft: Draft,
    fields: dict[str, DraftedField],
    labels: dict[UUID, SectionLabel],
) -> dict[str, DraftedField] | None:
    """Each field with the claims that fit its limit, the rest counted as removed; None when a
    required field is left without a claim."""
    kept: dict[str, DraftedField] = {}
    for name, written in fields.items():
        field = spec.field(name)
        assert field.max_length is not None
        try:
            claims = fitting(written.claims, labels, draft.language, max_length=field.max_length)
        except ValueError:
            # A cited section the corpus doesn't hold: the job's evidence and the corpus disagree.
            raise _refused(["fields", name], "unknown_section") from None
        if not claims:
            if field.required:
                return None
            continue
        removed = written.removed_claims + len(written.claims) - len(claims)
        kept[name] = DraftedField(claims=tuple(claims), removed_claims=removed)
    return kept


async def _with_citations(
    ctx: CommandContext, draft: Draft, fields: dict[str, DraftedField], alias: Alias
) -> dict[str, DraftedField]:
    """The fields with every section citation stored and its id set, the earlier run's dropped."""
    await drop_drafted(ctx, draft, draft.drafted.fields if draft.drafted else ())
    claims = [shown for field in fields.values() for shown in field.claims]
    verified = await store_citations(
        ctx, draft_owner(draft), VerifiedText(claims=tuple(s.claim for s in claims)), alias
    )
    stored = iter(s.evolve(claim=c) for s, c in zip(claims, verified.claims, strict=True))
    return {
        name: field.evolve(claims=tuple(next(stored) for _ in field.claims))
        for name, field in fields.items()
    }
