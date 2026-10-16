"""Document type specs from `docs/catalog/documents`, checked against the extraction models.

A spec is the reviewable side of a type: descriptions, classification hints, which fields are
critical, grounding terms for codes, the fact each field feeds and the plausibility rules. Its
field tree must equal its model's; `spec_problems` lists every difference, and the loader
refuses a spec with any (ADR-0016).
"""

import types
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from functools import cache
from pathlib import Path
from types import MappingProxyType
from typing import Literal, Self, Union, get_args, get_origin

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from raindeer.domain.extraction import EXTRACTION_MODELS
from raindeer.domain.extraction.common import ExtractedPeriod, FieldKind, FieldPath
from raindeer.domain.extraction.rules import ExtractionRule
from raindeer.domain.fact_keys import FACT_KEYS
from raindeer.domain.kinds import DocumentType
from raindeer.domain.values import FactValueType, Money

# Read from the repository checkout, like the onboarding spec (queries/catalog.py).
DOCUMENT_SPECS_DIR = Path(__file__).resolve().parents[4] / "docs" / "catalog" / "documents"

# Codes that can't be found in a document's text: they never need grounding terms.
_UNGROUNDED_CODES = {"other"}

_LEAF_KINDS: dict[type, FieldKind] = {
    str: FieldKind.TEXT,
    int: FieldKind.INTEGER,
    date: FieldKind.DATE,
    Money: FieldKind.MONEY,
    ExtractedPeriod: FieldKind.PERIOD,
}
_CONTAINER_KINDS = {FieldKind.OBJECT, FieldKind.LIST, FieldKind.TEXT_LIST}
_FACT_VALUE_TYPES = {
    FieldKind.MONEY: FactValueType.MONEY,
    FieldKind.INTEGER: FactValueType.INTEGER,
    FieldKind.DATE: FactValueType.DATE,
    FieldKind.PERIOD: FactValueType.PERIOD,
    FieldKind.CODE: FactValueType.CODE,
}


class DocumentSpecError(ValueError):
    """A document spec can't be read or doesn't agree with its model or the fact registry."""


class _Spec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Hints(_Spec):
    """Words that mark the type, for the classification prompt."""

    fi: tuple[str, ...] = Field(min_length=1)
    sv: tuple[str, ...] = Field(min_length=1)


class Where(_Spec):
    """Only list items whose code field is one of these codes feed the fact."""

    field: FieldPath
    in_: tuple[str, ...] = Field(alias="in", min_length=1)


class FactMapping(_Spec):
    """The fact a field feeds and how its validity is set.

    `month_of`: the month of that date field (periodic keys). `valid_from`/`valid_to`: from and
    to those date fields (other keys). A field inside a list feeds the fact summed per month.
    """

    key: str
    month_of: FieldPath | None = None
    valid_from: FieldPath | None = None
    valid_to: FieldPath | None = None
    where: Where | None = None
    aggregate: Literal["sum"] | None = None

    @model_validator(mode="after")
    def _one_validity(self) -> Self:
        if (self.month_of is None) == (self.valid_from is None):
            raise ValueError("set exactly one of month_of and valid_from")
        if self.month_of is not None and self.valid_to is not None:
            raise ValueError("valid_to goes with valid_from, not month_of")
        return self


def _unique_names(fields: tuple["FieldSpec", ...]) -> None:
    # A repeated name would let the later entry silently replace the one a reviewer read.
    names = [field.name for field in fields]
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        raise ValueError(f"field names repeat: {repeated}")


class FieldSpec(_Spec):
    name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    type: FieldKind
    description: str = Field(min_length=1)
    critical: bool = False
    # Code fields: every code with the words that ground it in the text (fi and sv).
    codes: dict[str, tuple[str, ...]] | None = None
    facts: tuple[FactMapping, ...] = ()
    # Object and list fields: the fields of the object or of each item.
    fields: tuple["FieldSpec", ...] | None = None

    @model_validator(mode="after")
    def _shape_fits_type(self) -> Self:
        if (self.codes is not None) != (self.type is FieldKind.CODE):
            raise ValueError(f"{self.name}: codes go with type code, and only there")
        nested = self.type in {FieldKind.OBJECT, FieldKind.LIST}
        if (self.fields is not None) != nested:
            raise ValueError(f"{self.name}: fields go with type object or list, and only there")
        if self.type in _CONTAINER_KINDS and (self.critical or self.facts):
            raise ValueError(f"{self.name}: only single values are critical or feed facts")
        if self.fields is not None:
            _unique_names(self.fields)
        return self


class DocumentSpec(_Spec):
    type: DocumentType
    version: int = Field(ge=1)
    description: str = Field(min_length=1)
    hints: Hints
    fields: tuple[FieldSpec, ...]
    rules: tuple[ExtractionRule, ...]
    # Ids of the golden documents of this type (filled in by task 3.3).
    golden_cases: tuple[str, ...]

    @model_validator(mode="after")
    def _top_names_unique(self) -> Self:
        _unique_names(self.fields)
        return self

    def flat_fields(self) -> dict[str, FieldSpec]:
        """Every field by its path; `[]` marks the items of a list."""
        flat: dict[str, FieldSpec] = {}
        _flatten(self.fields, "", flat)
        return flat


def _flatten(fields: tuple[FieldSpec, ...], prefix: str, flat: dict[str, FieldSpec]) -> None:
    for field in fields:
        path = prefix + field.name
        flat[path] = field
        if field.fields is not None:
            child = f"{path}[]." if field.type is FieldKind.LIST else f"{path}."
            _flatten(field.fields, child, flat)


@dataclass(frozen=True, slots=True)
class ModelField:
    kind: FieldKind
    nullable: bool
    required: bool
    codes: frozenset[str] | None = None


def model_field_tree(model: type[BaseModel]) -> dict[str, ModelField]:
    """Every field of an extraction model by its path, in the spec's terms."""
    tree: dict[str, ModelField] = {}
    _walk(model, "", tree)
    return tree


def _walk(model: type[BaseModel], prefix: str, tree: dict[str, ModelField]) -> None:
    for name, info in model.model_fields.items():
        path = prefix + name
        annotation, nullable = _without_none(info.annotation)
        required = info.is_required()
        if get_origin(annotation) is tuple:
            item = get_args(annotation)[0]
            if item is str:
                tree[path] = ModelField(FieldKind.TEXT_LIST, nullable, required)
            elif isinstance(item, type) and issubclass(item, BaseModel):
                tree[path] = ModelField(FieldKind.LIST, nullable, required)
                _walk(item, f"{path}[].", tree)
            else:
                raise DocumentSpecError(f"{model.__name__}.{path}: unsupported list item")
        elif isinstance(annotation, type) and issubclass(annotation, StrEnum):
            codes = frozenset(member.value for member in annotation)
            tree[path] = ModelField(FieldKind.CODE, nullable, required, codes)
        elif isinstance(annotation, type) and annotation in _LEAF_KINDS:
            tree[path] = ModelField(_LEAF_KINDS[annotation], nullable, required)
        elif isinstance(annotation, type) and issubclass(annotation, BaseModel):
            tree[path] = ModelField(FieldKind.OBJECT, nullable, required)
            _walk(annotation, f"{path}.", tree)
        else:
            raise DocumentSpecError(f"{model.__name__}.{path}: unsupported annotation")


def _without_none(annotation: object) -> tuple[object, bool]:
    if get_origin(annotation) in (Union, types.UnionType):
        args = [arg for arg in get_args(annotation) if arg is not type(None)]
        if len(args) == 1:
            return args[0], True
    return annotation, False


def _list_scope(path: str) -> str:
    """The list a path lies in (`entries[]`), or "" outside any list."""
    return path.rsplit("[]", 1)[0] + "[]" if "[]" in path else ""


def spec_problems(spec: DocumentSpec, model: type[BaseModel]) -> list[str]:
    """Every way the spec disagrees with its model, the fact registry or the rule kinds."""
    fields = spec.flat_fields()
    tree = model_field_tree(model)
    problems = _tree_problems(fields, tree)
    for path, field in fields.items():
        problems.extend(f"{path}: {p}" for p in _mapping_problems(field))
        for fact in field.facts:
            problems.extend(f"{path}: {p}" for p in _fact_problems(path, fact, tree))
            problems.extend(f"{path}: {p}" for p in _criticality_problems(path, fact, fields))
    for rule in spec.rules:
        refs = rule.referenced_fields()
        for path, kind in refs:
            found = tree.get(path)
            if found is None:
                problems.append(f"rule {rule.rule}: no field {path}")
            elif found.kind is not kind:
                problems.append(f"rule {rule.rule}: {path} is {found.kind}, needs {kind}")
        if len({_list_scope(path) for path, _ in refs} - {""}) > 1:
            problems.append(f"rule {rule.rule}: fields from more than one list")
    return problems


def _mapping_problems(field: FieldSpec) -> list[str]:
    """Several facts from one field must split its values, or an amount would count twice."""
    if len(field.facts) < 2:
        return []
    code_sets = [set(fact.where.in_) for fact in field.facts if fact.where is not None]
    if len(code_sets) < len(field.facts):
        return ["several facts from one field each need a where filter"]
    seen: set[str] = set()
    for codes in code_sets:
        if seen & codes:
            return [f"where filters overlap on {sorted(seen & codes)}"]
        seen |= codes
    return []


def _criticality_problems(path: str, fact: FactMapping, fields: dict[str, FieldSpec]) -> list[str]:
    """A value that feeds a fact, dates its validity or picks its key is grounded: critical."""
    sources = [path, fact.month_of, fact.valid_from, fact.valid_to]
    if fact.where is not None:
        sources.append(fact.where.field)
    return [
        f"{source} feeds {fact.key} but isn't critical"
        for source in sources
        if source is not None and source in fields and not fields[source].critical
    ]


def _tree_problems(fields: dict[str, FieldSpec], tree: dict[str, ModelField]) -> list[str]:
    problems = [f"{path}: in the model, not in the spec" for path in tree.keys() - fields.keys()]
    problems += [f"{path}: in the spec, not in the model" for path in fields.keys() - tree.keys()]
    for path in sorted(fields.keys() & tree.keys()):
        field, found = fields[path], tree[path]
        if field.type is not found.kind:
            problems.append(f"{path}: spec says {field.type}, model has {found.kind}")
            continue
        if field.codes is not None and frozenset(field.codes) != found.codes:
            problems.append(f"{path}: spec codes differ from the model's")
        if field.critical and field.codes is not None:
            bare = sorted(c for c, terms in field.codes.items() if not terms)
            if set(bare) - _UNGROUNDED_CODES:
                problems.append(f"{path}: critical codes without grounding terms: {bare}")
    return problems


def _fact_problems(path: str, fact: FactMapping, tree: dict[str, ModelField]) -> list[str]:
    key = FACT_KEYS.get(fact.key)
    if key is None:
        return [f"unknown fact key {fact.key}"]
    problems: list[str] = []
    field = tree.get(path)
    if field is None:
        return problems  # already reported by the tree comparison
    expected = _FACT_VALUE_TYPES.get(field.kind)
    if expected is not key.value_type:
        problems.append(f"{fact.key} expects {key.value_type}, field is {field.kind}")
    if key.codes is not None and field.codes is not None and not field.codes <= key.codes:
        problems.append(f"codes {sorted(field.codes - key.codes)} aren't allowed for {fact.key}")
    if key.periodic != (fact.month_of is not None):
        problems.append(f"{fact.key} needs {'month_of' if key.periodic else 'valid_from'}")

    scope = _list_scope(path)
    for date_path in (fact.month_of, fact.valid_from, fact.valid_to):
        if date_path is None:
            continue
        if date_path not in tree or tree[date_path].kind is not FieldKind.DATE:
            problems.append(f"validity field {date_path} isn't a date field")
        elif _list_scope(date_path) not in ("", scope):
            problems.append(f"validity field {date_path} is in another list")
    if scope:
        if fact.aggregate != "sum" or fact.month_of is None:
            problems.append("a field in a list feeds a fact only with aggregate sum and month_of")
        elif fact.month_of is not None and _list_scope(fact.month_of) != scope:
            problems.append("month_of must be a date of the same list item")
    elif fact.aggregate is not None:
        problems.append("aggregate applies only to fields in a list")

    if fact.where is not None:
        where = tree.get(fact.where.field)
        if where is None or where.kind is not FieldKind.CODE or where.codes is None:
            problems.append(f"where field {fact.where.field} isn't a code field")
        else:
            if _list_scope(fact.where.field) != scope:
                problems.append(f"where field {fact.where.field} is in another list")
            unknown = sorted(set(fact.where.in_) - where.codes)
            if unknown:
                problems.append(f"where codes {unknown} aren't codes of {fact.where.field}")
    return problems


def _read_spec(path: Path) -> DocumentSpec:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        return DocumentSpec.model_validate(raw)
    except (OSError, yaml.YAMLError, ValidationError) as error:
        raise DocumentSpecError(f"{path.name}: {error}") from error


def load_document_specs(directory: Path | None = None) -> dict[DocumentType, DocumentSpec]:
    """Read and check one spec per extracted type. Raises DocumentSpecError on any problem."""
    directory = directory or DOCUMENT_SPECS_DIR
    expected = {f"{t}.yaml" for t in EXTRACTION_MODELS}
    present = {path.name for path in directory.glob("*.yaml")}
    if present != expected:
        missing, extra = sorted(expected - present), sorted(present - expected)
        raise DocumentSpecError(f"{directory}: missing {missing}, without a model {extra}")

    specs: dict[DocumentType, DocumentSpec] = {}
    for document_type, model in EXTRACTION_MODELS.items():
        path = directory / f"{document_type}.yaml"
        spec = _read_spec(path)
        if spec.type is not document_type:
            raise DocumentSpecError(f"{path.name}: declares type {spec.type}")
        problems = spec_problems(spec, model)
        if problems:
            raise DocumentSpecError(f"{path.name}: " + "; ".join(problems))
        specs[document_type] = spec
    return specs


@cache
def document_specs() -> MappingProxyType[DocumentType, DocumentSpec]:
    """The checked specs from `docs/catalog/documents`, read once per process."""
    return MappingProxyType(load_document_specs())
