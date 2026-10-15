"""Scoring of one answer against its golden document (task 3.14; moved from `evals.text_path`).

A field is every leaf value of the type's spec, at its indexed path (`periods[1].amount`); an
object or list is not a field, its leaves are. Each field gets one result:
- `ok`: the answer has the golden value and validation didn't flag it;
- `review`: validation flagged it (`needs_review`), so it isn't proposed and the review asks;
- `wrong`: proposed with a value other than the golden one, an invented value included;
- `missing`: the golden document has a value, the answer has none, and nothing flagged it.

A field flagged only `missing` whose golden value is null (the document doesn't have it) is a
correct null: it counts as correct, and the report counts it separately (owner, 2026-10-15).
A null flagged for another reason (a value grounding caught) is not: validation nulls every
flagged field, so the answer's value can't be told from the payload.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from raindeer.domain.extraction.common import FieldKind
from raindeer.domain.models import FieldIssue
from raindeer.evals.documents.golden import GoldenDocument
from raindeer.intake.catalog import FieldSpec, document_specs
from raindeer.intake.classify import Classification

_INDEX = re.compile(r"\[\d+\]")


class FieldResult(StrEnum):
    OK = "ok"
    REVIEW = "review"
    WRONG = "wrong"
    MISSING = "missing"


@dataclass(frozen=True)
class FieldOutcome:
    path: str
    result: FieldResult
    critical: bool
    expected: object
    got: object
    # Validation's reason codes for a flagged field.
    reasons: tuple[str, ...] = ()

    @property
    def correct_null(self) -> bool:
        return (
            self.result is FieldResult.REVIEW
            and self.expected is None
            and self.reasons == ("missing",)
        )

    @property
    def correct(self) -> bool:
        return self.result is FieldResult.OK or self.correct_null


def classification_matches(golden: GoldenDocument, result: Classification | None) -> bool:
    """Type, draft flag and failure reason as the golden document has them; None (the call
    failed) never matches."""
    return (
        result is not None
        and result.document_type == golden.type
        and result.draft == golden.draft
        and result.failure == golden.expected_failure
    )


def field_outcomes(
    golden: GoldenDocument, payload: Mapping[str, Any] | None, issues: Sequence[FieldIssue]
) -> list[FieldOutcome]:
    """Every field of the golden extraction and of the answer's JSON form, by indexed path.
    `payload` None is an extraction that failed: nothing proposed."""
    if golden.type is None or golden.extraction is None:
        raise ValueError(f"{golden.id} has no golden extraction")
    spec = document_specs()[golden.type]
    expected: dict[str, object] = {}
    got: dict[str, object] = {}
    _leaves(spec.fields, golden.extraction, "", expected)
    _leaves(spec.fields, payload or {}, "", got)
    reasons: dict[str, list[str]] = {}
    for issue in issues:
        reasons.setdefault(issue.field, []).append(issue.reason)
    outcomes = []
    for path in sorted(expected.keys() | got.keys() | reasons.keys()):
        want, have = expected.get(path), got.get(path)
        outcomes.append(
            FieldOutcome(
                path=path,
                result=_result(want, have, flagged=path in reasons),
                critical=_critical(spec.fields, path),
                expected=want,
                got=have,
                reasons=tuple(reasons.get(path, ())),
            )
        )
    return outcomes


def field_pattern(path: str) -> str:
    """The path without its list indices (`periods[].amount`), to add up a field over items."""
    return _INDEX.sub("[]", path)


def _result(want: object, have: object, *, flagged: bool) -> FieldResult:
    if flagged:
        return FieldResult.REVIEW
    if want == have:
        return FieldResult.OK
    if have is None:
        return FieldResult.MISSING
    return FieldResult.WRONG


def _leaves(
    fields: Sequence[FieldSpec], data: Mapping[str, Any], prefix: str, out: dict[str, object]
) -> None:
    for field_spec in fields:
        path = prefix + field_spec.name
        value = data.get(field_spec.name)
        if field_spec.type is FieldKind.OBJECT and field_spec.fields is not None:
            _leaves(field_spec.fields, value or {}, f"{path}.", out)
        elif field_spec.type is FieldKind.LIST and field_spec.fields is not None:
            for index, item in enumerate(value or []):
                _leaves(field_spec.fields, item, f"{path}[{index}].", out)
        else:
            out[path] = value


def _critical(fields: Sequence[FieldSpec], path: str) -> bool:
    """The `critical` flag of the field at an indexed path (`periods[1].amount`)."""
    current: FieldSpec | None = None
    level: Sequence[FieldSpec] = fields
    for step in path.split("."):
        name = step.split("[", 1)[0]
        current = next(f for f in level if f.name == name)
        level = current.fields or ()
    return current is not None and current.critical
