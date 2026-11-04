"""What the agent eval's questions and claims point at (task 7.8): corpus sections with the words
that decide them, and a persona's objects by golden document, since seeded ids are new on every
seed. The runner (task 7.8b) resolves a golden object to the seeded one.
"""

from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Final, Self

import yaml
from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError, model_validator

from raindeer.corpus.statutes import STATUTES
from raindeer.domain.claims import SlotName
from raindeer.domain.corpus import Language, SectionKey, StatuteId
from raindeer.domain.kinds import Locale

# A golden document id, e.g. "aleksi-housing-allowance-revised" (evals/golden/extraction/).
GoldenId = Annotated[str, StringConstraints(pattern=r"^[a-z]+(-[a-z0-9]+)+$")]
# A persona file's name under evals/personas/.
PersonaName = Annotated[str, StringConstraints(pattern=r"^[a-z]+$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]

# The values an answer may name by slot (ADR-0024). Task 7.11's resolver resolves every one.
SLOT_NAMES: Final = frozenset(
    {
        "decision.amount",
        "decision.period",
        "decision.income_basis_monthly",
        "decision.decision_date",
        "decision.sent_date",
        "decision.appeal.period_days",
        "deadline.due_date",
    }
)


class GoldenSetError(ValueError):
    """A file of the agent eval is missing or malformed."""


class Golden(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


def known_slots(slots: frozenset[SlotName]) -> frozenset[SlotName]:
    unknown = sorted(slots - SLOT_NAMES)
    if unknown:
        raise ValueError(f"unknown slots: {', '.join(unknown)}")
    return slots


def corpus_language(locale: Locale) -> Language:
    """The corpus wording a claim in `locale` cites: Swedish for Swedish, else Finnish
    (ADR-0024: an English answer cites the Finnish wording)."""
    return Language.SWE if locale is Locale.SV else Language.FIN


class SectionCite(Golden):
    statute: StatuteId
    section: SectionKey
    # Words of the section's heading or text in force on the citing entry's `as_of`.
    quote: Text

    @model_validator(mode="after")
    def _in_the_corpus(self) -> Self:
        if self.statute not in STATUTES:
            raise ValueError(f"statute {self.statute} is not in the corpus")
        return self


class GoldenObjectType(StrEnum):
    DECISION = "decision"
    DEADLINE = "deadline"
    DOCUMENT = "document"


class GoldenObject(Golden):
    """A Kela letter's decision row or its deadline, or a document, of the entry's persona."""

    type: GoldenObjectType
    document: GoldenId
    # The decision row of a letter with several periods, by its start.
    period_start: date | None = None

    @model_validator(mode="after")
    def _period_on_letters(self) -> Self:
        if self.type is GoldenObjectType.DOCUMENT and self.period_start is not None:
            raise ValueError("period_start names a decision row; a document has none")
        return self


def load_file[M: BaseModel](path: Path, model: type[M], error: type[GoldenSetError]) -> M:
    """Read a YAML file into `model`, every problem in one `error` naming the file."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        return model.model_validate(data)
    except (OSError, yaml.YAMLError) as exc:
        raise error(f"{path}: cannot read ({type(exc).__name__})") from None
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in e['loc'])}: {e['msg']}"
            for e in exc.errors(include_url=False, include_context=False)
        )
        raise error(f"{path}: {problems}") from None
