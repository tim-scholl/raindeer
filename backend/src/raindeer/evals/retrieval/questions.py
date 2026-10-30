"""The retrieval eval's questions, `evals/golden/retrieval/questions.yaml` (task 5.6, ADR-0021).

Everyday questions with the date they are asked on and the sections that answer them; any one
accepted section in the results is a hit. Each accepted section carries the words from its
wording in force on `as_of` that decide it, so the mapping can be checked against the fixtures.
The owner signs the questions off before the search is tuned; they are not changed to fit
results afterwards.
"""

from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Final, Self

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from raindeer.corpus.statutes import STATUTES
from raindeer.domain.corpus import Language, NonEmptyText, SectionKey, StatuteId
from raindeer.evals.documents.paths import REPO_DIR

QUESTIONS_FILE: Final = REPO_DIR / "evals" / "golden" / "retrieval" / "questions.yaml"


class QuestionsError(ValueError):
    """The questions file is missing or malformed."""


class _Golden(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Tag(StrEnum):
    # The answer is what a word means in the act.
    DEFINITION = "definition"
    # Sections of more than one act answer it.
    CROSS_ACT = "cross_act"
    # Asked on a past date, when the section read differently from today.
    PAST = "past"


class AcceptedSection(_Golden):
    statute: StatuteId
    section: SectionKey
    # Words of the section's heading or text in force on the question's `as_of`.
    quote: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Question(_Golden):
    id: str = Field(pattern=r"^(fi|sv)-\d{2}$")
    language: Language
    as_of: date
    question: NonEmptyText
    tags: frozenset[Tag] = frozenset()
    # One line: why these sections answer the question.
    reason: NonEmptyText
    accepted: tuple[AcceptedSection, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _known_and_distinct(self) -> Self:
        unknown = sorted({a.statute for a in self.accepted} - set(STATUTES))
        if unknown:
            raise ValueError(f"statutes not in the corpus: {', '.join(unknown)}")
        sections = [(a.statute, a.section) for a in self.accepted]
        if len(set(sections)) != len(sections):
            raise ValueError("a section is accepted twice")
        return self

    def statutes(self) -> frozenset[StatuteId]:
        return frozenset(a.statute for a in self.accepted)


class QuestionSet(_Golden):
    version: NonEmptyText
    questions: tuple[Question, ...]

    @model_validator(mode="after")
    def _unique_ids(self) -> Self:
        ids = [q.id for q in self.questions]
        if len(set(ids)) != len(ids):
            raise ValueError("question ids must be unique")
        return self

    def in_language(self, language: Language) -> tuple[Question, ...]:
        return tuple(q for q in self.questions if q.language == language)


def load_questions(path: Path = QUESTIONS_FILE) -> QuestionSet:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        return QuestionSet.model_validate(data)
    except (OSError, yaml.YAMLError) as error:
        raise QuestionsError(f"{path}: cannot read ({type(error).__name__})") from None
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in e['loc'])}: {e['msg']}"
            for e in error.errors(include_url=False, include_context=False)
        )
        raise QuestionsError(f"{path}: {problems}") from None
