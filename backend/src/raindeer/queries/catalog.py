"""GET /v1/catalog: what the product can do. Forms and chat tools are generated from it.

The onboarding spec is read from `docs/catalog/onboarding.yaml` when the app starts; each
question gets its value type, unit and codes from the fact key registry, not from the YAML.
The working texts (`text_en`, `help_en`) are for review and are not served; the UI takes its
texts from the i18n files. A draft type with a spec in `docs/catalog/drafts` carries it, without
its templates, texts and golden cases (task 7.9); the other draft types are codes. Document and
scenario types stay empty until phases 3 and 6.
"""

from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import Field, NonNegativeInt, PositiveInt, field_validator, model_validator

from raindeer.domain.corpus import SectionKey, StatuteId
from raindeer.domain.drafts import DraftFieldKind, DraftType
from raindeer.domain.fact_keys import FACT_KEYS, Unit, fact_key
from raindeer.domain.findings import Identifier
from raindeer.domain.kinds import AppealType, BenefitCode, DocumentType, Locale, ScenarioType
from raindeer.domain.refs import ObjectType
from raindeer.domain.values import Code, FactValueType
from raindeer.drafts.catalog import DraftSpec, DraftSpecError, load_draft_specs
from raindeer.queries._view import ViewModel

# Read from the repository checkout; an API image without the repo needs another way to ship
# the catalog (parked in STATUS.md).
ONBOARDING_SPEC = Path(__file__).resolve().parents[4] / "docs" / "catalog" / "onboarding.yaml"


class CatalogError(ValueError):
    """The catalog files don't match the expected format or the fact key registry."""


def _registered(key: str) -> str:
    if key not in FACT_KEYS:
        raise ValueError(f"unknown fact key {key!r}")
    return key


class ShowIfIn(ViewModel):
    """Ask only if the answer to `fact_key` is one of these codes."""

    fact_key: str
    in_: list[str] = Field(alias="in")

    _key = field_validator("fact_key")(_registered)

    @model_validator(mode="after")
    def _codes_allowed(self) -> Self:
        # A misspelt code would quietly hide the question.
        codes = fact_key(self.fact_key).codes
        if codes is None or not set(self.in_) <= codes:
            raise ValueError(f"show_if codes don't match the codes of {self.fact_key}")
        return self


class ShowIfAnswered(ViewModel):
    """Ask only if `fact_key` was answered."""

    fact_key: str
    answered: Literal[True]

    _key = field_validator("fact_key")(_registered)


class _QuestionSpec(ViewModel):
    id: str
    fact_key: str
    required: bool
    show_if: ShowIfIn | ShowIfAnswered | None = None
    text_en: str
    help_en: str | None = None

    _key = field_validator("fact_key")(_registered)


class _SectionSpec(ViewModel):
    id: str
    questions: list[_QuestionSpec]


class _OnboardingSpec(ViewModel):
    type: Literal["onboarding"]
    version: int
    sections: list[_SectionSpec]


class OnboardingQuestion(ViewModel):
    id: str
    fact_key: str
    required: bool
    show_if: ShowIfIn | ShowIfAnswered | None
    value_type: FactValueType
    unit: Unit | None
    # Allowed codes for a code question; None means any well-formed code.
    codes: list[str] | None


class OnboardingSection(ViewModel):
    id: str
    questions: list[OnboardingQuestion]


class OnboardingCatalog(ViewModel):
    version: int
    sections: list[OnboardingSection]


class DocumentTypeEntry(ViewModel):
    code: DocumentType


class ScenarioTypeEntry(ViewModel):
    code: ScenarioType


class DraftSourceSpec(ViewModel):
    """An object a draft may start from."""

    object_type: ObjectType
    # Set for a decision: the appeal route it must name (an `appeal` needs `appeal`).
    appeal_type: AppealType | None
    # Set for a decision: the benefits it may be about. The UI offers the draft only for a
    # decision about one of them (task 7.10).
    benefits: list[BenefitCode]


class DraftFieldSpec(ViewModel):
    name: Identifier
    kind: DraftFieldKind
    required: bool
    max_length: PositiveInt | None
    # The codes a `choice` field takes; None for the other kinds.
    codes: list[Code] | None


class RequiredCitation(ViewModel):
    statute_id: StatuteId
    section_key: SectionKey
    # Needed for a source decision about this benefit; None: for every draft of the type.
    benefit: BenefitCode | None


class DraftSpecView(ViewModel):
    """A draft type's catalog spec (ADR-0025), without its templates and golden cases."""

    version: NonNegativeInt
    # The languages the letter can be written in.
    languages: list[Locale]
    # Empty: the draft starts from nothing.
    sources: list[DraftSourceSpec]
    # One code: fixed; several: the user picks. Texts come from the i18n files.
    recipient_codes: list[Code]
    submit_to_codes: list[Code]
    fields: list[DraftFieldSpec]
    required_citations: list[RequiredCitation]


class DraftTypeEntry(ViewModel):
    code: DraftType
    # None until the type's spec exists.
    spec: DraftSpecView | None


class CatalogView(ViewModel):
    document_types: list[DocumentTypeEntry]
    scenario_types: list[ScenarioTypeEntry]
    draft_types: list[DraftTypeEntry]
    onboarding: OnboardingCatalog


def _question(spec: _QuestionSpec) -> OnboardingQuestion:
    key = fact_key(spec.fact_key)
    return OnboardingQuestion(
        id=spec.id,
        fact_key=spec.fact_key,
        required=spec.required,
        show_if=spec.show_if,
        value_type=key.value_type,
        unit=key.unit,
        codes=None if key.codes is None else sorted(key.codes),
    )


def _draft_spec_view(spec: DraftSpec) -> DraftSpecView:
    return DraftSpecView(
        version=spec.version,
        languages=list(spec.languages),
        sources=[
            DraftSourceSpec(
                object_type=s.object_type, appeal_type=s.appeal_type, benefits=list(s.benefits)
            )
            for s in spec.sources
        ],
        recipient_codes=[r.code for r in spec.recipients],
        submit_to_codes=[s.code for s in spec.where_to_submit],
        fields=[
            DraftFieldSpec(
                name=f.name,
                kind=f.kind,
                required=f.required,
                max_length=f.max_length,
                codes=list(spec.choice_codes(f)) if f.kind is DraftFieldKind.CHOICE else None,
            )
            for f in spec.fields
        ],
        required_citations=[
            RequiredCitation(statute_id=c.statute, section_key=c.section, benefit=c.benefit)
            for c in spec.required_citations
        ],
    )


def load_catalog(
    onboarding_path: Path | None = None, drafts_dir: Path | None = None
) -> CatalogView:
    """Read and check the catalog files. Raises CatalogError, so a broken spec stops startup."""
    onboarding_path = onboarding_path or ONBOARDING_SPEC
    try:
        raw = yaml.safe_load(onboarding_path.read_text(encoding="utf-8"))
        spec = _OnboardingSpec.model_validate(raw)
    except (OSError, yaml.YAMLError, ValueError) as error:
        raise CatalogError(f"{onboarding_path}: {error}") from error
    try:
        draft_specs = load_draft_specs(drafts_dir)
    except DraftSpecError as error:
        raise CatalogError(str(error)) from error
    onboarding = OnboardingCatalog(
        version=spec.version,
        sections=[
            OnboardingSection(id=s.id, questions=[_question(q) for q in s.questions])
            for s in spec.sections
        ],
    )
    return CatalogView(
        document_types=[],
        scenario_types=[],
        draft_types=[
            DraftTypeEntry(
                code=code,
                spec=_draft_spec_view(draft_specs[code]) if code in draft_specs else None,
            )
            for code in DraftType
        ],
        onboarding=onboarding,
    )
