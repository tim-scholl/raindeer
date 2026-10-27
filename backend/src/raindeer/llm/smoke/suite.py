"""Load the smoke suite config (`evals/smoke/suite.yaml`) and the test page it checks against.

The config names roles (lower-case `Alias` member names), never alias strings, like the prompt
files (task 2.4). Each role lists its required and informational checks, or why it is skipped.
"""

import re
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from raindeer.llm.aliases import Alias

# The suite runs from the source tree: backend/src/raindeer/llm/smoke/ -> the repository root.
EVALS_DIR = Path(__file__).resolve().parents[5] / "evals"
SUITE_FILE = EVALS_DIR / "smoke" / "suite.yaml"
TEST_PAGE_DIR = EVALS_DIR / "fixtures" / "smoke"

_CODE_LINE = re.compile(r"^Tarkistuskoodi: (TEST-[A-Z0-9-]+)$", re.MULTILINE)

type Level = Literal["required", "informational"]


class Check(StrEnum):
    # Declaration order is the order cases run and are reported in.
    JSON_SCHEMA = "json_schema"
    TOOL_CALL = "tool_call"
    FINNISH = "finnish"
    LONG_CONTEXT = "long_context"
    VISION_CODE = "vision_code"
    EMBED_DIMENSION = "embed_dimension"
    EMBED_SAME_VECTOR = "embed_same_vector"
    EMBED_PARAPHRASE = "embed_paraphrase"
    OCR_IMAGE = "ocr_image"
    OCR_PDF = "ocr_pdf"
    RERANK_FINNISH = "rerank_finnish"
    RERANK_SWEDISH = "rerank_swedish"


# An alias's checks all go through one client method family.
_KINDS: dict[str, frozenset[Check]] = {
    "chat": frozenset(
        {Check.JSON_SCHEMA, Check.TOOL_CALL, Check.FINNISH, Check.LONG_CONTEXT, Check.VISION_CODE}
    ),
    "embed": frozenset({Check.EMBED_DIMENSION, Check.EMBED_SAME_VECTOR, Check.EMBED_PARAPHRASE}),
    "ocr": frozenset({Check.OCR_IMAGE, Check.OCR_PDF}),
    "rerank": frozenset({Check.RERANK_FINNISH, Check.RERANK_SWEDISH}),
}

_ROLES = {alias.name.lower(): alias for alias in Alias}


class SuiteError(ValueError):
    """The suite config is missing, malformed or inconsistent."""


@dataclass(frozen=True)
class AliasSuite:
    alias: Alias
    required: tuple[Check, ...]
    informational: tuple[Check, ...]
    # The context the gateway sets for the alias (num_ctx), for the long-context check.
    context: int | None
    # The configured embedding dimension, for the embedding checks.
    dimension: int | None
    # Why the alias isn't checked at all (e.g. not mapped yet); then it has no checks.
    skip: str | None

    @property
    def role(self) -> str:
        return self.alias.name.lower()

    def cases(self) -> list[tuple[Check, Level]]:
        """Each check with its level, in `Check` order."""
        levels: dict[Check, Level] = {c: "required" for c in self.required}
        levels |= {c: "informational" for c in self.informational}
        return [(check, levels[check]) for check in Check if check in levels]


@dataclass(frozen=True)
class LongContext:
    fill: float
    chars_per_token: float
    needle_at: float


@dataclass(frozen=True)
class RerankInputs:
    query: str
    passages: tuple[str, ...]
    # Index of the passage the reranker must put first.
    relevant: int


@dataclass(frozen=True)
class Inputs:
    needle_code: str
    embed_anchor: str
    embed_paraphrase: str
    embed_unrelated: str
    rerank_finnish: RerankInputs
    rerank_swedish: RerankInputs


@dataclass(frozen=True)
class SmokePage:
    """The synthetic page (task 2.1) as text, PNG and PDF, and the code printed on it."""

    text: str = field(repr=False)
    code: str
    png: bytes = field(repr=False)
    pdf: bytes = field(repr=False)


@dataclass(frozen=True)
class Suite:
    source: Path
    version: str
    long_context: LongContext
    # In `Alias` order.
    aliases: dict[Alias, AliasSuite]
    inputs: Inputs
    page: SmokePage
    prompts_dir: Path


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _LongContextFile(_Strict):
    fill: float = Field(gt=0, le=1)
    chars_per_token: float = Field(gt=0)
    needle_at: float = Field(ge=0, lt=1)


class _AliasFile(_Strict):
    required: list[str] = []
    informational: list[str] = []
    context: int | None = Field(default=None, gt=0)
    dimension: int | None = Field(default=None, gt=0)
    skip: str | None = None


class _RerankInputsFile(_Strict):
    query: str = Field(min_length=1)
    passages: list[str] = Field(min_length=2)
    relevant: int = Field(ge=0)

    @model_validator(mode="after")
    def _relevant_is_a_passage(self) -> "_RerankInputsFile":
        if self.relevant >= len(self.passages):
            raise ValueError(f"relevant {self.relevant} is not a passage index")
        return self


class _InputsFile(_Strict):
    needle_code: str = Field(pattern=r"^TEST-[A-Z0-9-]+$")
    embed_anchor: str = Field(min_length=1)
    embed_paraphrase: str = Field(min_length=1)
    embed_unrelated: str = Field(min_length=1)
    rerank_finnish: _RerankInputsFile
    rerank_swedish: _RerankInputsFile


class _SuiteFile(_Strict):
    version: str = Field(pattern=r"^v[1-9][0-9]*$")
    long_context: _LongContextFile
    aliases: dict[str, _AliasFile]
    inputs: _InputsFile


def load_suite(path: Path = SUITE_FILE, *, test_page_dir: Path = TEST_PAGE_DIR) -> Suite:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        spec = _SuiteFile.model_validate(data)
    except (OSError, yaml.YAMLError) as error:
        raise SuiteError(f"{path}: cannot read the suite ({type(error).__name__})") from None
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in e['loc'])}: {e['msg']}"
            for e in error.errors(include_url=False, include_context=False)
        )
        raise SuiteError(f"{path}: {problems}") from None
    unknown = sorted(spec.aliases.keys() - _ROLES.keys())
    if unknown:
        raise SuiteError(f"{path}: unknown role(s): {', '.join(unknown)}")
    missing = [role for role in _ROLES if role not in spec.aliases]
    if missing:
        raise SuiteError(f"{path}: no entry for: {', '.join(missing)}")
    return Suite(
        source=path,
        version=spec.version,
        long_context=LongContext(**spec.long_context.model_dump()),
        aliases={
            alias: _alias_suite(path, alias, spec.aliases[role]) for role, alias in _ROLES.items()
        },
        inputs=_inputs(spec.inputs),
        page=_load_test_page(test_page_dir),
        prompts_dir=path.parent / "prompts",
    )


def _inputs(spec: _InputsFile) -> Inputs:
    def rerank(case: _RerankInputsFile) -> RerankInputs:
        return RerankInputs(case.query, tuple(case.passages), case.relevant)

    return Inputs(
        needle_code=spec.needle_code,
        embed_anchor=spec.embed_anchor,
        embed_paraphrase=spec.embed_paraphrase,
        embed_unrelated=spec.embed_unrelated,
        rerank_finnish=rerank(spec.rerank_finnish),
        rerank_swedish=rerank(spec.rerank_swedish),
    )


def _alias_suite(path: Path, alias: Alias, spec: _AliasFile) -> AliasSuite:
    where = f"{path}: {alias.name.lower()}"
    names = spec.required + spec.informational
    try:
        checks = [Check(name) for name in names]
    except ValueError as error:
        raise SuiteError(f"{where}: {error}") from None
    if len(set(checks)) != len(checks):
        raise SuiteError(f"{where}: a check is listed more than once")
    if spec.skip is not None:
        if checks:
            raise SuiteError(f"{where}: a skipped alias lists no checks")
    elif not checks:
        raise SuiteError(f"{where}: no checks and no skip reason")
    if checks and not any(set(checks) <= kind for kind in _KINDS.values()):
        raise SuiteError(f"{where}: checks must all be of one kind (chat, embed, ocr or rerank)")
    if Check.LONG_CONTEXT in checks and spec.context is None:
        raise SuiteError(f"{where}: long_context needs the alias's context")
    if Check.EMBED_DIMENSION in checks and spec.dimension is None:
        raise SuiteError(f"{where}: embed_dimension needs the configured dimension")
    return AliasSuite(
        alias=alias,
        required=tuple(Check(name) for name in spec.required),
        informational=tuple(Check(name) for name in spec.informational),
        context=spec.context,
        dimension=spec.dimension,
        skip=spec.skip,
    )


def _load_test_page(directory: Path) -> SmokePage:
    text = (directory / "test-page.txt").read_text(encoding="utf-8")
    match = _CODE_LINE.search(text)
    if match is None:
        raise SuiteError(f"{directory / 'test-page.txt'}: no 'Tarkistuskoodi: TEST-…' line")
    return SmokePage(
        text=text,
        code=match.group(1),
        png=(directory / "test-page.png").read_bytes(),
        pdf=(directory / "test-page.pdf").read_bytes(),
    )
