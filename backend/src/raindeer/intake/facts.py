"""Facts from an extraction: the values to propose and the ones the review must ask for.

Pure: no I/O, no models. `record_extraction` (task 3.11) proposes `FactPlan.proposed`;
`review_document` (task 3.12) requires an answer for every `FactPlan.missing` (ADR-0016).

A fact depends on its value field, the date fields its validity comes from and the code field
its `where` filter reads. A dependency that failed validation turns the fact into a missing
value instead of a proposal. One exception: a `valid_to` field that is only `missing` (null)
means open-ended, as the specs describe it ("null for an agreement until further notice").

List fields are summed per key and month. An entry that failed makes its month's total missing;
an entry without a usable date becomes a missing value of its own, whose month the user gives.
"""

import calendar
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from pydantic import BaseModel, ValidationError

from raindeer.domain.extraction import EXTRACTION_MODELS
from raindeer.domain.extraction.common import ExtractedPeriod
from raindeer.domain.fact_keys import fact_key, validate_fact_value
from raindeer.domain.kinds import DocumentType
from raindeer.domain.models import Extraction
from raindeer.domain.values import (
    CodeValue,
    DatePeriod,
    DateValue,
    FactValue,
    IntegerValue,
    Money,
    MoneyValue,
    PeriodValue,
)
from raindeer.intake.catalog import DocumentSpec, FactMapping

# intake/validation.py's ReasonCode.MISSING; compared as a string, as stored field issues hold it.
_MISSING = "missing"


@dataclass(frozen=True, slots=True)
class ProposedFact:
    key: str
    value: FactValue
    valid_from: date | None
    valid_to: date | None


@dataclass(frozen=True, slots=True)
class MissingFact:
    """A fact the document should give but whose value, date or type failed validation.

    `field` is the value's indexed path; with `key` it names the slot the review answers.
    `validity_known`: the validity below is as read; otherwise the user gives it (periodic keys:
    the month) and the known parts are only a hint.
    """

    key: str
    field: str
    valid_from: date | None
    valid_to: date | None
    validity_known: bool


@dataclass(frozen=True, slots=True)
class FactPlan:
    proposed: tuple[ProposedFact, ...]
    missing: tuple[MissingFact, ...]


def plan_facts(
    spec: DocumentSpec, extraction: BaseModel, issues: Mapping[str, Collection[str]]
) -> FactPlan:
    """The facts `extraction` feeds, per its spec's fact mappings, in spec order.

    `issues`: reason codes by indexed path (`entries[2].gross`) for every field that failed
    validation; the extraction holds those fields as null.
    """
    plan = _Plan(extraction, issues)
    for path, field in spec.flat_fields().items():
        for mapping in field.facts:
            if "[]" in path:
                plan.summed(path, mapping)
            else:
                plan.single(path, mapping)
    slots = [(slot.key, slot.field) for slot in plan.missing]
    if len(set(slots)) != len(slots):
        # The review answers a slot by key and field; two alike would hide one of them.
        raise ValueError(f"{spec.type}: two missing values share a key and field")
    return FactPlan(proposed=tuple(plan.proposed), missing=tuple(plan.missing))


def plan_stored(extraction: Extraction, specs: Mapping[DocumentType, DocumentSpec]) -> FactPlan:
    """The plan for a recorded extraction: its payload holds failed fields as null, and its
    field issues give their reasons."""
    document_type = DocumentType(extraction.schema_type)
    try:
        model = EXTRACTION_MODELS[document_type].model_validate(extraction.payload)
    except ValidationError:
        # `from None`: pydantic's message quotes the decrypted values (AGENTS.md rule 6).
        raise ValueError(f"extraction {extraction.id} doesn't fit its model") from None
    issues: dict[str, set[str]] = {}
    for issue in extraction.validation_errors:
        issues.setdefault(issue.field, set()).add(issue.reason)
    return plan_facts(specs[document_type], model, issues)


def fact_value(value: object) -> FactValue | None:
    """The fact value for an extracted value; None when it can't be one (an incomplete period)."""
    if isinstance(value, Money):
        return MoneyValue(value=value)
    if isinstance(value, StrEnum):
        return CodeValue(value=value.value)
    if isinstance(value, bool):
        raise TypeError("no extraction field holds a boolean")
    if isinstance(value, int):
        return IntegerValue(value=value)
    if isinstance(value, date):
        return DateValue(value=value)
    if isinstance(value, ExtractedPeriod):
        if value.start is None or (value.end is not None and value.end < value.start):
            return None
        return PeriodValue(value=DatePeriod(start=value.start, end=value.end))
    raise TypeError(f"no fact value for a {type(value).__name__}")


def month_bounds(day: date) -> tuple[date, date]:
    last = calendar.monthrange(day.year, day.month)[1]
    return day.replace(day=1), day.replace(day=last)


class _Plan:
    def __init__(self, extraction: BaseModel, issues: Mapping[str, Collection[str]]) -> None:
        self._extraction = extraction
        self._issues = issues
        self.proposed: list[ProposedFact] = []
        self.missing: list[MissingFact] = []

    def single(self, path: str, mapping: FactMapping) -> None:
        where = mapping.where
        where_failed = where is not None and self._failed(where.field)
        if where is not None and not where_failed and not _matches(self._get(where.field), mapping):
            return
        validity, validity_known = self._validity(mapping)
        value = None if self._failed(path) else self._get(path)
        converted = None if value is None else fact_value(value)
        if converted is not None and validity_known and not where_failed:
            self._propose(mapping.key, converted, *validity)
        elif value is not None or self._failed(path):
            self.missing.append(MissingFact(mapping.key, path, *validity, validity_known))
        # Otherwise the document left an optional value empty: nothing to propose or ask.

    def summed(self, path: str, mapping: FactMapping) -> None:
        # The catalog check allows list fields only with `aggregate: sum` and `month_of` in
        # the same list item.
        assert mapping.month_of is not None
        totals: dict[date, Money] = {}
        # The first entry that failed, per month: its path names the month's slot.
        failed: dict[date, str] = {}
        undated: list[MissingFact] = []
        for index in range(self._length(path)):
            value_path = _item(path, index)
            where_failed = False
            if mapping.where is not None:
                where_path = _item(mapping.where.field, index)
                where_failed = self._failed(where_path)
                if not where_failed and not _matches(self._get(where_path), mapping):
                    continue
            month_path = _item(mapping.month_of, index)
            day = None if self._failed(month_path) else self._get(month_path)
            if not isinstance(day, date):
                undated.append(MissingFact(mapping.key, value_path, None, None, False))
                continue
            month = day.replace(day=1)
            value = self._get(value_path)
            if where_failed or self._failed(value_path) or not isinstance(value, Money):
                failed.setdefault(month, value_path)
            else:
                totals[month] = totals.get(month, Money.zero()) + value
        for month in sorted(totals.keys() | failed.keys()):
            first, last = month_bounds(month)
            if month in failed:
                self.missing.append(MissingFact(mapping.key, failed[month], first, last, True))
            else:
                self._propose(mapping.key, MoneyValue(value=totals[month]), first, last)
        self.missing.extend(undated)

    def _validity(self, mapping: FactMapping) -> tuple[tuple[date | None, date | None], bool]:
        """(valid_from, valid_to) as read, and whether every part of it passed validation."""
        if mapping.month_of is not None:
            day = None if self._failed(mapping.month_of) else self._get(mapping.month_of)
            if not isinstance(day, date):
                return (None, None), False
            return month_bounds(day), True
        known = True
        dates: list[date | None] = []
        for path, open_when_missing in ((mapping.valid_from, False), (mapping.valid_to, True)):
            if path is None:
                dates.append(None)
                continue
            reasons = self._issues.get(path, ())
            if reasons and not (open_when_missing and set(reasons) == {_MISSING}):
                known = False
            day = None if reasons else self._get(path)
            dates.append(day if isinstance(day, date) else None)
        return (dates[0], dates[1]), known

    def _propose(self, key: str, value: FactValue, start: date | None, end: date | None) -> None:
        validate_fact_value(key, value)
        if fact_key(key).periodic and start is None:
            raise ValueError(f"{key}: a periodic fact needs its month")
        self.proposed.append(ProposedFact(key, value, start, end))

    def _failed(self, path: str) -> bool:
        return bool(self._issues.get(path))

    def _get(self, path: str) -> object:
        target: object = self._extraction
        for name, index in _steps(path):
            target = getattr(target, name)
            if index is not None:
                assert isinstance(target, tuple)
                target = target[index]
        return target

    def _length(self, path: str) -> int:
        list_path = path.split("[]", 1)[0]
        items = self._get(list_path)
        assert isinstance(items, tuple)
        return len(items)


def _matches(code: object, mapping: FactMapping) -> bool:
    assert mapping.where is not None
    return isinstance(code, StrEnum) and code.value in mapping.where.in_


def _item(path: str, index: int) -> str:
    """`entries[].gross` with index 2 is `entries[2].gross`."""
    return path.replace("[]", f"[{index}]", 1)


def _steps(path: str) -> list[tuple[str, int | None]]:
    steps: list[tuple[str, int | None]] = []
    for part in path.split("."):
        name, _, rest = part.partition("[")
        steps.append((name, int(rest.rstrip("]")) if rest else None))
    return steps
