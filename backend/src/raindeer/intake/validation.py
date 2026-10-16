"""Deterministic checks on an extraction: the spec's plausibility rules and grounding (ADR-0016).

Pure: no I/O, no models. The schema check already happened when the model's answer was parsed
into the extraction model. A field that fails a check is `needs_review` with reason codes; the
result's payload has it set to null. Results and errors name fields and reason codes, never
values.

Grounding looks for every critical value in the document's text after normalising Finnish and
Swedish formats. It errs towards review: an amount inside a longer number (`1 234,56` holds no
`234,56`) or a whole-euro figure without a currency marker isn't found. The flip side: a number
printed just before a thousands group is read as part of it (`rivi 1 200,00` holds 1 200,00).
"""

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum
from types import MappingProxyType
from typing import Any

from pydantic import BaseModel

from raindeer.domain.extraction import EXTRACTION_MODELS
from raindeer.domain.extraction.common import ExtractedPeriod, FieldKind
from raindeer.domain.extraction.rules import (
    AmountRange,
    DateOrder,
    DateRange,
    DateWithin,
    ExtractionRule,
    IntegerRange,
    PeriodOrder,
    SumEquals,
)
from raindeer.domain.values import Money
from raindeer.intake.catalog import DocumentSpec, FieldSpec


class ReasonCode(StrEnum):
    MISSING = "missing"
    NOT_IN_TEXT = "not_in_text"
    OUT_OF_RANGE = "out_of_range"
    DATE_ORDER = "date_order"
    OUTSIDE_PERIOD = "outside_period"
    PERIOD_ORDER = "period_order"
    SUM_MISMATCH = "sum_mismatch"


class FieldStatus(StrEnum):
    OK = "ok"
    NEEDS_REVIEW = "needs_review"


@dataclass(frozen=True, slots=True)
class FieldCheck:
    reasons: tuple[ReasonCode, ...] = ()

    @property
    def status(self) -> FieldStatus:
        return FieldStatus.NEEDS_REVIEW if self.reasons else FieldStatus.OK


@dataclass(frozen=True, slots=True)
class ValidationResult[T: BaseModel]:
    # Every value of the extraction by its path, list items indexed: `periods[1].amount`.
    fields: Mapping[str, FieldCheck]
    # The extraction with every `needs_review` field set to null. Kept out of repr: it holds
    # the values.
    payload: T = field(repr=False)

    def needs_review(self) -> dict[str, tuple[ReasonCode, ...]]:
        return {path: check.reasons for path, check in self.fields.items() if check.reasons}


@dataclass(frozen=True, slots=True)
class _Leaf:
    spec: FieldSpec
    value: object


def validate_extraction[T: BaseModel](
    spec: DocumentSpec, extraction: T, text: str, received_on: date
) -> ValidationResult[T]:
    """Check `extraction` against its spec and the document's `text`.

    `received_on` is the day the document was received, in Europe/Helsinki; `date_range` rules
    count from it.
    """
    model = EXTRACTION_MODELS.get(spec.type)
    if model is not type(extraction):
        raise ValueError(f"the extraction is not a {spec.type} extraction")

    leaves: dict[str, _Leaf] = {}
    list_lengths: dict[str, int] = {}
    _collect(spec.fields, extraction, "", leaves, list_lengths)

    issues: dict[str, set[ReasonCode]] = {path: set() for path in leaves}
    for path, leaf in leaves.items():
        if leaf.spec.critical and _is_empty(leaf.value):
            issues[path].add(ReasonCode.MISSING)

    for rule in spec.rules:
        for path, reason in _rule_failures(rule, leaves, list_lengths, received_on):
            issues[path].add(reason)

    index = _TextIndex.build(text)
    for path, leaf in leaves.items():
        if leaf.spec.critical and not _is_empty(leaf.value) and not index.grounds(leaf):
            issues[path].add(ReasonCode.NOT_IN_TEXT)

    fields = {path: FieldCheck(tuple(sorted(reasons))) for path, reasons in issues.items()}
    failed = [path for path, check in fields.items() if check.reasons]
    return ValidationResult(fields=MappingProxyType(fields), payload=_without(extraction, failed))


# --- The extraction's values ----------------------------------------------------------------


def _collect(
    specs: tuple[FieldSpec, ...],
    model: object,
    prefix: str,
    leaves: dict[str, _Leaf],
    list_lengths: dict[str, int],
) -> None:
    for spec in specs:
        path = prefix + spec.name
        value: object = getattr(model, spec.name)
        if spec.type is FieldKind.OBJECT:
            _collect(spec.fields or (), value, f"{path}.", leaves, list_lengths)
        elif spec.type is FieldKind.LIST:
            if not isinstance(value, tuple):
                raise TypeError(f"{path} is not a list")
            list_lengths[path] = len(value)
            for position, item in enumerate(value):
                _collect(spec.fields or (), item, f"{path}[{position}].", leaves, list_lengths)
        else:
            leaves[path] = _Leaf(spec, value)


def _is_empty(value: object) -> bool:
    if isinstance(value, ExtractedPeriod):
        return value.start is None and value.end is None
    # Models often answer "" for a value they couldn't find; it would ground anywhere.
    if isinstance(value, str):
        return not _normalise(value)
    return value is None


def _typed[V](leaves: dict[str, _Leaf], path: str, kind: type[V]) -> V | None:
    if path not in leaves:
        raise ValueError(f"a rule refers to {path}, which the extraction doesn't have")
    value = leaves[path].value
    if value is None:
        return None
    if not isinstance(value, kind):
        raise TypeError(f"{path} is not a {kind.__name__}")
    return value


def _without[T: BaseModel](extraction: T, paths: list[str]) -> T:
    """A copy of `extraction` with the values at `paths` set to null."""
    raw = extraction.model_dump()
    for path in paths:
        *parents, last = _steps(path)
        node: Any = raw
        for step in parents:
            node = node[step]
        node[last] = None
    return type(extraction).model_validate(raw)


def _steps(path: str) -> Iterator[str | int]:
    for part in path.split("."):
        name, _, position = part.partition("[")
        yield name
        if position:
            yield int(position.rstrip("]"))


# --- Plausibility rules ---------------------------------------------------------------------


def _rule_failures(
    rule: ExtractionRule,
    leaves: dict[str, _Leaf],
    list_lengths: dict[str, int],
    received_on: date,
) -> Iterator[tuple[str, ReasonCode]]:
    """The fields a failed rule marks: every field it reads (`rules.py`). A rule is skipped
    when a value it reads is null; a critical one is then already `missing`."""
    if isinstance(rule, SumEquals):
        yield from _sum_failures(rule, leaves, list_lengths)
        return
    paths = tuple(path for path, _ in rule.referenced_fields())
    for concrete in _per_item(paths, list_lengths):
        failed = _check(rule, concrete, leaves, received_on)
        if failed is not None:
            for path in concrete.values():
                yield path, failed


def _per_item(paths: tuple[str, ...], list_lengths: dict[str, int]) -> list[dict[str, str]]:
    """One mapping from spec path to concrete path per list item the rule runs on."""
    scopes = {path.split("[]")[0] for path in paths if "[]" in path}
    if len(scopes) > 1:
        raise ValueError(f"a rule mixes two lists: {sorted(scopes)}")
    if not scopes:
        return [{path: path for path in paths}]
    scope = scopes.pop()
    return [
        {path: path.replace("[]", f"[{position}]", 1) for path in paths}
        for position in range(list_lengths.get(scope, 0))
    ]


def _check(
    rule: ExtractionRule, at: dict[str, str], leaves: dict[str, _Leaf], received_on: date
) -> ReasonCode | None:
    match rule:
        case DateRange():
            day = _typed(leaves, at[rule.field], date)
            if day is None:
                return None
            earliest = _years_before(received_on, rule.max_years_back)
            latest = received_on + timedelta(days=rule.max_days_ahead)
            return None if earliest <= day <= latest else ReasonCode.OUT_OF_RANGE
        case DateOrder():
            earlier = _typed(leaves, at[rule.earlier], date)
            later = _typed(leaves, at[rule.later], date)
            if earlier is None or later is None or earlier <= later:
                return None
            return ReasonCode.DATE_ORDER
        case DateWithin():
            day = _typed(leaves, at[rule.field], date)
            period = _typed(leaves, at[rule.period], ExtractedPeriod)
            if day is None or period is None:
                return None
            before = period.start is not None and day < period.start
            after = period.end is not None and day > period.end
            return ReasonCode.OUTSIDE_PERIOD if before or after else None
        case PeriodOrder():
            period = _typed(leaves, at[rule.field], ExtractedPeriod)
            if period is None or period.start is None or period.end is None:
                return None
            return ReasonCode.PERIOD_ORDER if period.end < period.start else None
        case AmountRange():
            amount = _typed(leaves, at[rule.field], Money)
            if amount is None or rule.min_cents <= amount.cents <= rule.max_cents:
                return None
            return ReasonCode.OUT_OF_RANGE
        case IntegerRange():
            number = _typed(leaves, at[rule.field], int)
            if number is None or rule.min <= number <= rule.max:
                return None
            return ReasonCode.OUT_OF_RANGE
        case SumEquals():
            raise ValueError("sum_equals is checked over whole lists")


def _years_before(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year - years)
    except ValueError:  # 29 February in a year without one
        return day.replace(year=day.year - years, day=28)


def _sum_failures(
    rule: SumEquals, leaves: dict[str, _Leaf], list_lengths: dict[str, int]
) -> Iterator[tuple[str, ReasonCode]]:
    """`total` = plus - minus, a path inside a list summing over its items."""

    def expand(path: str) -> list[str]:
        if "[]" not in path:
            return [path]
        scope = path.split("[]")[0]
        return [path.replace("[]", f"[{n}]", 1) for n in range(list_lengths.get(scope, 0))]

    def amounts(paths: tuple[str, ...]) -> list[tuple[str, Money | None]]:
        return [(each, _typed(leaves, each, Money)) for path in paths for each in expand(path)]

    total = amounts((rule.total,))
    plus = amounts(rule.plus)
    minus = amounts(rule.minus)
    read = total + plus + minus
    if any(amount is None for _, amount in read):
        return
    computed = sum(amount.cents for _, amount in plus if amount is not None) - sum(
        amount.cents for _, amount in minus if amount is not None
    )
    stated = sum(amount.cents for _, amount in total if amount is not None)
    if computed != stated:
        for path, _ in read:
            yield path, ReasonCode.SUM_MISMATCH


# --- Grounding ------------------------------------------------------------------------------

_SOFT_HYPHEN = "\u00ad"
# A word broken at a line end: `Kansan-` / `eläkelaitos`, after whitespace is collapsed.
_LINE_END_HYPHEN = re.compile(r"(?<=\w)- (?=[a-zåäö])")

# Runs on text from `_normalise_lines`: a line break is `\n`, other whitespace one space.
_AMOUNT = re.compile(
    # Not inside a longer number, nor the day of an ISO date (`2026-08-04 350,00`).
    r"(?<![\d.,])(?<!\d-)"
    # Euros: thousands grouped by a space, a line break or a dot, or ungrouped.
    r"(?P<euros>\d{1,3}(?:[ .\n]\d{3})+|\d+)"
    # Cents after a decimal comma, maybe split there by a line break (not by a space: `9, 10`
    # lists provisions); not a percentage or hours.
    r"(?:,\n?(?P<cents>\d{2})(?!\d)(?![ \n]?(?:%|h\b))"
    # Whole euros need a currency marker: a bare number is as likely a year or a reference.
    r"|,-|[ \n]?(?:€|(?:euroa|euro|eur)\b)|[ \n](?-i:e)\b)",
    re.IGNORECASE,
)
_YEAR = r"(?P<year>\d{4}|\d{2})(?!\d)"
# `23.10.2026`, `23.10.26` and `23. 10. 2026`: spaces only with a four-digit year, so list and
# version numbers (`1. 2. 10.`) aren't dates.
_NUMERIC_DATE = re.compile(
    r"(?<![\d.])(?P<day>\d{1,2})\.(?: ?(?P<month>\d{1,2})\. ?(?P<year>\d{4})"
    r"|(?P<short_month>\d{1,2})\.(?P<short_year>\d{2}))(?!\d)"
)
_ISO_DATE = re.compile(r"(?<!\d)(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})(?!\d)")
# `1.8.-31.8.2026` and `1.-31.8.2026`: the start takes the end's month and year.
_YEARLESS_START = re.compile(
    r"(?<![\d.])(?P<day>\d{1,2})\.(?: ?(?P<month>\d{1,2})\.)? ?[-\u2013\u2014] ?"
    r"(?P<end_day>\d{1,2})\. ?(?P<end_month>\d{1,2})\. ?" + _YEAR
)
_MONTHS = {
    name: number
    for names in (
        (
            "tammikuuta",
            "helmikuuta",
            "maaliskuuta",
            "huhtikuuta",
            "toukokuuta",
            "kesäkuuta",
            "heinäkuuta",
            "elokuuta",
            "syyskuuta",
            "lokakuuta",
            "marraskuuta",
            "joulukuuta",
        ),
        (
            "januari",
            "februari",
            "mars",
            "april",
            "maj",
            "juni",
            "juli",
            "augusti",
            "september",
            "oktober",
            "november",
            "december",
        ),
    )
    for number, name in enumerate(names, start=1)
}
_NAMED_DATE = re.compile(
    r"(?<![\d.])(?P<day>\d{1,2})\.? (?P<month>" + "|".join(_MONTHS) + r") (?P<year>\d{4})(?!\d)",
    re.IGNORECASE,
)
# Not part of an amount, a date (`14. syyskuuta`, `2026-09-14`) or a range (`8-16`).
_INTEGER = re.compile(r"(?<![\d.,\-\u2013])\d+(?![\d.]|,\d|[-\u2013]\d)")


_WHITESPACE = re.compile(r"\s+")
_LINE_BREAKS = frozenset("\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029")


def _normalise(text: str) -> str:
    """Every whitespace run (line breaks, no-break spaces) as one space; soft hyphens gone."""
    return " ".join(text.replace(_SOFT_HYPHEN, "").split())


def _normalise_lines(text: str) -> str:
    """As `_normalise`, but a whitespace run with a line break in it becomes one `\\n`."""

    def collapse(match: re.Match[str]) -> str:
        return "\n" if _LINE_BREAKS.intersection(match[0]) else " "

    return _WHITESPACE.sub(collapse, text.replace(_SOFT_HYPHEN, "").strip())


def amounts_in(text: str) -> frozenset[int]:
    """Every amount in the text, in cents, as Finnish documents print them."""
    found: set[int] = set()
    for match in _AMOUNT.finditer(_normalise_lines(text)):
        euros = int(re.sub(r"[ .\n]", "", match["euros"]))
        found.add(euros * 100 + int(match["cents"] or 0))
    return frozenset(found)


def dates_in(text: str) -> frozenset[date]:
    """Every date in the text: `23.10.2026`, `23.10.26`, `2026-10-23`, `23. lokakuuta 2026`,
    `23 oktober 2026`, and a period's yearless start (`1.8.-31.8.2026`)."""
    normalised = _normalise(text)
    found: set[date] = set()
    for match in _NUMERIC_DATE.finditer(normalised):
        if match["year"]:
            _add_date(found, int(match["year"]), int(match["month"]), int(match["day"]))
        else:
            year = _full_year(match["short_year"])
            _add_date(found, year, int(match["short_month"]), int(match["day"]))
    for match in _ISO_DATE.finditer(normalised):
        _add_date(found, int(match["year"]), int(match["month"]), int(match["day"]))
    for match in _NAMED_DATE.finditer(normalised):
        month = _MONTHS[match["month"].casefold()]
        _add_date(found, int(match["year"]), month, int(match["day"]))
    for match in _YEARLESS_START.finditer(normalised):
        end_month, day = int(match["end_month"]), int(match["day"])
        month = int(match["month"]) if match["month"] else end_month
        year = _full_year(match["year"])
        # `1.12.-31.1.2027` starts in the year before.
        if (month, day) > (end_month, int(match["end_day"])):
            year -= 1
        _add_date(found, year, month, day)
    return frozenset(found)


def _full_year(digits: str) -> int:
    return 2000 + int(digits) if len(digits) == 2 else int(digits)


def _add_date(found: set[date], year: int, month: int, day: int) -> None:
    try:
        found.add(date(year, month, day))
    except ValueError:  # not a calendar date, e.g. 31.2.
        return


@dataclass(frozen=True, slots=True)
class _TextIndex:
    """What the document's text holds, parsed once."""

    amounts: frozenset[int]
    dates: frozenset[date]
    integers: frozenset[int]
    # Case-folded text, and the same with line-end hyphens joined.
    haystacks: tuple[str, ...]

    @classmethod
    def build(cls, text: str) -> "_TextIndex":
        normalised = _normalise(text)
        folded = normalised.casefold()
        return cls(
            amounts=amounts_in(text),
            dates=dates_in(text),
            integers=frozenset(int(match[0]) for match in _INTEGER.finditer(normalised)),
            haystacks=(folded, _LINE_END_HYPHEN.sub("", folded)),
        )

    def grounds(self, leaf: _Leaf) -> bool:
        value = leaf.value
        match leaf.spec.type:
            case FieldKind.MONEY if isinstance(value, Money):
                return value.cents in self.amounts
            case FieldKind.DATE if isinstance(value, date):
                return value in self.dates
            case FieldKind.PERIOD if isinstance(value, ExtractedPeriod):
                ends = (value.start, value.end)
                return all(day in self.dates for day in ends if day is not None)
            case FieldKind.INTEGER if isinstance(value, int):
                return value in self.integers
            case FieldKind.CODE if isinstance(value, str):
                return self._has_code(leaf.spec, value)
            case FieldKind.TEXT if isinstance(value, str):
                return self._has_text(value)
        raise TypeError(f"{leaf.spec.name}: no grounding for a {leaf.spec.type} value")

    def _has_code(self, spec: FieldSpec, code: str) -> bool:
        terms = (spec.codes or {}).get(code, ())
        # A code without terms (`other`) names nothing a text could show.
        if not terms:
            return True
        # A term matches at a word start with any ending: Finnish inflects (`OmaKelassa`).
        return any(
            re.search(r"(?<!\w)" + re.escape(_normalise(term).casefold()), haystack)
            for term in terms
            for haystack in self.haystacks
        )

    def _has_text(self, value: str) -> bool:
        needle = _normalise(value).casefold()
        return any(needle in haystack for haystack in self.haystacks)
