"""Draft type specs from `docs/catalog/drafts` (ADR-0025).

A spec is the reviewable side of a draft type: the objects it starts from, the recipient and
where to submit, its fields with their kinds and limits, the letter's template per language, the
sections its drafted text must be able to cite, and golden cases. The texts are legal content the
owner signs off.

`load_draft_specs` refuses a spec that breaks the format: a field kind with the wrong limits, a
source condition that doesn't fit the type, a template that leaves out a field or names an
unknown one, a citation outside the corpus registry. Whether each citation resolves in the corpus
needs the database, so `raindeer.drafts.citations` checks it apart (on the fixtures in the
tests): the API starts before the corpus is ingested. This module stays free of the corpus tools
and the commands, which load it.

Templates are fixed text with `{name}` placeholders: a field by its name, `{recipient}` for the
recipient's name and `{benefit_name}` for the source decision's benefit, both in the letter's
language. An optional field's placeholder stands alone on its line, so the renderer (task 7.10)
can drop the line when the field is empty. The blanks the user fills in by hand (name,
henkilötunnus, signature) are template text: none of them is stored (ADR-0009).
"""

import re
from collections.abc import Iterable
from datetime import date
from functools import cache
from pathlib import Path
from types import MappingProxyType
from typing import Annotated, Final, Self

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PositiveInt,
    StringConstraints,
    ValidationError,
    model_validator,
)

from raindeer.corpus.statutes import STATUTES
from raindeer.domain.corpus import Language, SectionKey, StatuteId
from raindeer.domain.drafts import DRAFT_SLOTS, DRAFT_TEXT_LIMIT, DraftFieldKind, DraftType
from raindeer.domain.findings import Identifier
from raindeer.domain.kinds import AppealType, BenefitCode, Locale
from raindeer.domain.refs import ObjectType
from raindeer.domain.values import Code

# Read from the repository checkout, like the onboarding and document specs.
DRAFT_SPECS_DIR: Final = Path(__file__).resolve().parents[4] / "docs" / "catalog" / "drafts"

# Letters are written in an official language; the corpus wording each one cites.
LETTER_LANGUAGES: Final = MappingProxyType({Locale.FI: Language.FIN, Locale.SV: Language.SWE})
# Template placeholders the catalog fills, not a field.
RECIPIENT: Final = "recipient"
BENEFIT_NAME: Final = "benefit_name"
_CATALOG_PLACEHOLDERS = frozenset({RECIPIENT, BENEFIT_NAME})
# The route a type's source decision must name (ADR-0025).
_APPEAL_ROUTES = MappingProxyType(
    {
        DraftType.APPEAL: AppealType.APPEAL,
        DraftType.RECONSIDERATION_REQUEST: AppealType.RECONSIDERATION,
    }
)
PLACEHOLDER = re.compile(r"\{([a-z][a-z0-9_]*)\}")


def draft_type_for_route(route: AppealType) -> DraftType:
    """The draft that answers a decision appealed by `route`: "the appeal" of the decision."""
    (draft_type,) = (t for t, r in _APPEAL_ROUTES.items() if r is route)
    return draft_type


_Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
# A text in some locales; which ones each use needs is checked on the spec.
type Texts = dict[Locale, _Text]


class DraftSpecError(ValueError):
    """A draft spec can't be read or breaks the format."""


class _Spec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class SourceSpec(_Spec):
    """An object a draft may start from; for a decision, the route it must name (None: any) and
    the benefits it may be about, every one named, so each has its name and citations."""

    object_type: ObjectType
    appeal_type: AppealType | None = None
    benefits: tuple[BenefitCode, ...] = ()

    @model_validator(mode="after")
    def _conditions_on_decisions(self) -> Self:
        decision = self.object_type is ObjectType.DECISION
        if not decision and (self.appeal_type or self.benefits):
            raise ValueError("appeal_type and benefits are conditions on a decision")
        if decision and not self.benefits:
            raise ValueError("a decision source names the benefits it takes")
        return self


class Recipient(_Spec):
    code: Code
    # The name in the letter, and the working text for the i18n files.
    name: Texts


class SubmitTo(_Spec):
    code: Code
    # Working text for the i18n files: how and where the user submits it.
    text: Texts


class FieldSpec(_Spec):
    name: Identifier
    kind: DraftFieldKind
    required: bool = True
    # `user_text` and `drafted`: characters.
    max_length: PositiveInt | None = None
    # `choice`: each code with its words in the letter. The recipient choice takes its codes
    # from the recipients.
    codes: dict[Code, Texts] | None = None
    # `slot`: the value it shows.
    slot: str | None = None
    # Working text for the reviewer.
    description: _Text | None = None


class RequiredCitation(_Spec):
    """A section the drafted text must be able to cite; for one benefit, or for every source."""

    statute: StatuteId
    section: SectionKey
    benefit: BenefitCode | None = None
    # Words of the section in force, per letter language, for the reviewer and the corpus check.
    quote: Texts


class LegalText(_Spec):
    """A source outside the corpus, quoted as catalog text (ADR-0025: GDPR Art. 15)."""

    source_id: _Text
    title: _Text
    article: _Text
    url: _Text
    checked_on: date
    text: Texts


class GoldenCase(_Spec):
    """A seeded persona's source object and the choices the case makes."""

    persona: Identifier
    # A golden document and, for a letter with several period rows, the row's start.
    document: _Text | None = None
    period_start: date | None = None
    language: Locale
    choices: dict[Identifier, Code] = {}


class DraftSpec(_Spec):
    type: DraftType
    version: int = Field(ge=1)
    description: _Text
    languages: tuple[Locale, ...] = Field(min_length=1)
    sources: tuple[SourceSpec, ...]
    # Benefit codes the sources take, with their names in the letter.
    benefit_names: dict[BenefitCode, Texts] = {}
    recipients: tuple[Recipient, ...]
    where_to_submit: tuple[SubmitTo, ...]
    fields: tuple[FieldSpec, ...] = Field(min_length=1)
    templates: dict[Locale, _Text]
    required_citations: tuple[RequiredCitation, ...] = ()
    legal_texts: tuple[LegalText, ...] = ()
    golden_cases: tuple[GoldenCase, ...] = Field(min_length=1)

    def field(self, name: str) -> FieldSpec:
        for found in self.fields:
            if found.name == name:
                return found
        raise KeyError(name)

    def benefits(self) -> frozenset[BenefitCode]:
        return frozenset(b for source in self.sources for b in source.benefits)

    def citations_for(self, benefit: BenefitCode | None) -> tuple[RequiredCitation, ...]:
        """The citations a draft from a decision about `benefit` needs: its own and the general
        ones."""
        return tuple(c for c in self.required_citations if c.benefit in (None, benefit))

    def choice_codes(self, spec: FieldSpec) -> tuple[str, ...]:
        if spec.name == RECIPIENT:
            return tuple(r.code for r in self.recipients)
        return tuple(spec.codes or {})


def _repeated(values: Iterable[object]) -> list[str]:
    seen: set[object] = set()
    repeated: set[str] = set()
    for value in values:
        if value in seen:
            repeated.add(str(value))
        seen.add(value)
    return sorted(repeated)


def _texts_problems(label: str, texts: Texts, locales: Iterable[Locale]) -> list[str]:
    missing = sorted(set(locales) - set(texts))
    return [f"{label}: no text in {', '.join(missing)}"] if missing else []


def _field_problems(spec: DraftSpec, field: FieldSpec) -> list[str]:
    name, kind = field.name, field.kind
    problems: list[str] = []
    text_kind = kind in {DraftFieldKind.USER_TEXT, DraftFieldKind.DRAFTED}
    if text_kind != (field.max_length is not None):
        problems.append(f"{name}: max_length goes with user_text and drafted, and only there")
    if name == RECIPIENT and kind is not DraftFieldKind.CHOICE:
        problems.append(f"{name}: the recipient is a choice of the recipients or none")
    if kind is DraftFieldKind.CHOICE and name == RECIPIENT:
        if field.codes is not None:
            problems.append(f"{name}: the recipient choice takes its codes from the recipients")
        if len(spec.recipients) < 2:
            problems.append(f"{name}: a recipient choice needs several recipients")
    elif (kind is DraftFieldKind.CHOICE) != bool(field.codes):
        problems.append(f"{name}: codes go with choice, and only there")
    for code, labels in (field.codes or {}).items():
        problems += _texts_problems(f"{name}.{code}", labels, spec.languages)
    if (kind is DraftFieldKind.SLOT) != (field.slot is not None):
        problems.append(f"{name}: slot goes with kind slot, and only there")
    if field.slot is not None:
        if field.slot not in DRAFT_SLOTS:
            problems.append(f"{name}: {field.slot} isn't a slot a draft may name")
        # Every draft slot reads the source decision (DRAFT_SLOTS are `decision.*`), so a draft
        # from anything else couldn't fill it.
        elif not spec.sources or any(
            s.object_type is not ObjectType.DECISION for s in spec.sources
        ):
            problems.append(f"{name}: a decision slot needs every source to be a decision")
    if name in _CATALOG_PLACEHOLDERS - {RECIPIENT}:
        problems.append(f"{name}: the name of a catalog placeholder")
    return problems


def _source_problems(spec: DraftSpec) -> list[str]:
    problems: list[str] = []
    route = _APPEAL_ROUTES.get(spec.type)
    if route is not None:
        if not spec.sources:
            problems.append(f"{spec.type} starts from a decision")
        wrong = [s for s in spec.sources if s.appeal_type is not route]
        if wrong:
            problems.append(f"{spec.type} starts only from a decision appealed by {route}")
    if set(spec.benefit_names) != spec.benefits():
        problems.append("benefit_names must name exactly the benefits the sources take")
    for benefit, names in spec.benefit_names.items():
        problems += _texts_problems(f"benefit_names.{benefit}", names, spec.languages)
    return problems


def _addressing_problems(spec: DraftSpec) -> list[str]:
    problems: list[str] = []
    if not spec.recipients:
        problems.append("no recipient")
    if not spec.where_to_submit:
        problems.append("no place to submit")
    for label, codes in (
        ("recipient", [r.code for r in spec.recipients]),
        ("where_to_submit", [s.code for s in spec.where_to_submit]),
    ):
        if _repeated(codes):
            problems.append(f"{label} codes repeat: {_repeated(codes)}")
    for recipient in spec.recipients:
        problems += _texts_problems(f"recipient {recipient.code}", recipient.name, Locale)
    for place in spec.where_to_submit:
        problems += _texts_problems(f"where_to_submit {place.code}", place.text, Locale)
    choice = any(f.name == RECIPIENT and f.kind is DraftFieldKind.CHOICE for f in spec.fields)
    if len(spec.recipients) > 1 and not choice:
        problems.append("several recipients need a recipient choice field")
    return problems


def _template_problems(spec: DraftSpec, locale: Locale, template: str) -> list[str]:
    problems: list[str] = []
    named = PLACEHOLDER.findall(template)
    allowed = {f.name for f in spec.fields} | {RECIPIENT}
    if spec.benefit_names:
        allowed.add(BENEFIT_NAME)
    unknown = sorted(set(named) - allowed)
    if unknown:
        problems.append(f"template {locale}: unknown placeholders {unknown}")
    if "{" in PLACEHOLDER.sub("", template) or "}" in PLACEHOLDER.sub("", template):
        problems.append(f"template {locale}: a brace outside a placeholder")
    required = {f.name for f in spec.fields} | {RECIPIENT}
    if spec.benefit_names:
        required.add(BENEFIT_NAME)
    for name in sorted(required):
        count = named.count(name)
        if count != 1:
            problems.append(f"template {locale}: {{{name}}} appears {count} times, not once")
    lines = template.splitlines()
    for field in spec.fields:
        if not field.required and f"{{{field.name}}}" not in lines:
            problems.append(f"template {locale}: optional {{{field.name}}} isn't alone on a line")
    return problems


def _citation_problems(spec: DraftSpec) -> list[str]:
    problems: list[str] = []
    keys = [(c.statute, c.section, c.benefit) for c in spec.required_citations]
    if _repeated(keys):
        problems.append(f"citations repeat: {_repeated(keys)}")
    for citation in spec.required_citations:
        label = f"citation {citation.statute} {citation.section}"
        if citation.statute not in STATUTES:
            problems.append(f"{label}: the statute isn't in the corpus")
        if citation.benefit is not None and citation.benefit not in spec.benefits():
            problems.append(f"{label}: no source takes {citation.benefit}")
        problems += _texts_problems(label, citation.quote, spec.languages)
    for text in spec.legal_texts:
        problems += _texts_problems(f"legal text {text.source_id}", text.text, spec.languages)
    if any(f.kind is DraftFieldKind.DRAFTED for f in spec.fields):
        # The drafter cites from these; a source benefit with nothing to cite couldn't be drafted.
        for benefit in spec.benefits() or {None}:
            if not spec.citations_for(benefit):
                problems.append(f"drafted text has nothing to cite for {benefit or 'the draft'}")
    return problems


def _golden_problems(spec: DraftSpec) -> list[str]:
    problems: list[str] = []
    choices = {f.name: f for f in spec.fields if f.kind is DraftFieldKind.CHOICE}
    for index, case in enumerate(spec.golden_cases):
        label = f"golden case {index + 1}"
        if case.language not in spec.languages:
            problems.append(f"{label}: the letter isn't written in {case.language}")
        if (case.document is None) != (not spec.sources):
            problems.append(f"{label}: a document exactly when the draft starts from one")
        for name, code in case.choices.items():
            if name not in choices:
                problems.append(f"{label}: {name} isn't a choice field")
            elif code not in spec.choice_codes(choices[name]):
                problems.append(f"{label}: {code} isn't a code of {name}")
    return problems


def spec_problems(spec: DraftSpec) -> list[str]:
    """Every way the spec breaks the format; empty for a spec the loader accepts."""
    problems: list[str] = []
    unexpected = sorted(set(spec.languages) - set(LETTER_LANGUAGES))
    if unexpected:
        problems.append(f"letters aren't written in {unexpected}")
    if _repeated(spec.languages):
        problems.append("languages repeat")
    if set(spec.templates) != set(spec.languages):
        problems.append("a template for each language, and only those")
    if _repeated(f.name for f in spec.fields):
        problems.append(f"field names repeat: {_repeated(f.name for f in spec.fields)}")
    limits = sum(f.max_length or 0 for f in spec.fields)
    if limits > DRAFT_TEXT_LIMIT:
        problems.append(f"the fields' limits add up to {limits}, above {DRAFT_TEXT_LIMIT}")
    for field in spec.fields:
        problems += _field_problems(spec, field)
    problems += _source_problems(spec)
    problems += _addressing_problems(spec)
    for locale, template in spec.templates.items():
        problems += _template_problems(spec, locale, template)
    problems += _citation_problems(spec)
    problems += _golden_problems(spec)
    return problems


def _read_spec(path: Path) -> DraftSpec:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        return DraftSpec.model_validate(raw)
    except (OSError, yaml.YAMLError, ValidationError) as error:
        raise DraftSpecError(f"{path.name}: {error}") from error


def load_draft_specs(directory: Path | None = None) -> dict[DraftType, DraftSpec]:
    """Read and check every spec in the directory, one file per draft type. Types without a file
    have no spec yet. Raises DraftSpecError on any problem."""
    directory = directory or DRAFT_SPECS_DIR
    known = {f"{t}.yaml": t for t in DraftType}
    specs: dict[DraftType, DraftSpec] = {}
    for path in sorted(directory.glob("*.yaml")):
        draft_type = known.get(path.name)
        if draft_type is None:
            raise DraftSpecError(f"{path.name}: not a draft type")
        spec = _read_spec(path)
        if spec.type is not draft_type:
            raise DraftSpecError(f"{path.name}: declares type {spec.type}")
        problems = spec_problems(spec)
        if problems:
            raise DraftSpecError(f"{path.name}: " + "; ".join(problems))
        specs[draft_type] = spec
    return specs


@cache
def draft_specs() -> MappingProxyType[DraftType, DraftSpec]:
    """The checked specs from `docs/catalog/drafts`, read once per process."""
    return MappingProxyType(load_draft_specs())
