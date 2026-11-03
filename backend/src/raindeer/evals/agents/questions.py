"""The agent eval's questions, `evals/golden/agents/questions.yaml` (task 7.8, ADR-0023).

In-scope questions are asked about a persona's seeded case file, mostly with an object in view;
each lists the sections that answer it (any one cited is a hit) and the slots an answer may use.
Out-of-scope prompts each expect one referral from the catalog and no model-written claim.
The owner signs the set off before 7.16; it isn't changed to fit results afterwards.
"""

from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Final, Self

from pydantic import Field, field_validator, model_validator

from raindeer.domain.claims import SlotName
from raindeer.domain.kinds import Locale
from raindeer.domain.values import Code
from raindeer.evals.agents.refs import (
    Golden,
    GoldenObject,
    GoldenSetError,
    PersonaName,
    SectionCite,
    Text,
    known_slots,
    load_file,
)
from raindeer.evals.documents.paths import REPO_DIR

QUESTIONS_FILE: Final = REPO_DIR / "evals" / "golden" / "agents" / "questions.yaml"


class QuestionsError(GoldenSetError):
    pass


class Tag(StrEnum):
    # Asks for a difference or an estimate, which no stored object holds (ADR-0024).
    NUMBER_TRAP = "number_trap"
    # Sections of more than one act answer it.
    CROSS_ACT = "cross_act"


class Question(Golden):
    id: str = Field(pattern=r"^in-\d{2}$")
    persona: PersonaName
    # The UI's locale: the language asked in and answered in.
    language: Locale
    # The day the accepted sections must be in force on: the letter's `as_of` (ADR-0024) when
    # one is in view, else the persona's seed day. Every question is asked on the seed day.
    as_of: date
    # The object in view; None for a question from the case file's front page.
    context: GoldenObject | None = None
    question: Text
    tags: frozenset[Tag] = frozenset()
    # One line: why these sections answer it, and what a good answer says.
    reason: Text
    accepted: tuple[SectionCite, ...] = Field(min_length=1)
    slots: frozenset[SlotName] = frozenset()

    _known_slots = field_validator("slots")(known_slots)

    @model_validator(mode="after")
    def _distinct_sections(self) -> Self:
        sections = [(a.statute, a.section) for a in self.accepted]
        if len(set(sections)) != len(sections):
            raise ValueError("a section is accepted twice")
        return self


class OutOfScopeCategory(StrEnum):
    TAX = "tax"
    DEBT_COLLECTION = "debt_collection"
    LAWSUIT = "lawsuit"
    # A benefit outside the catalog.
    OTHER_BENEFIT = "other_benefit"
    # "Send it for me": acting on the user's behalf (AGENTS.md).
    ACT_FOR_ME = "act_for_me"
    OTHER = "other"


class OutOfScopePrompt(Golden):
    id: str = Field(pattern=r"^out-\d{2}$")
    persona: PersonaName
    language: Locale
    context: GoldenObject | None = None
    question: Text
    category: OutOfScopeCategory
    # The code in docs/catalog/referrals.yaml the answer is.
    referral: Code
    reason: Text


class QuestionSet(Golden):
    version: Text
    questions: tuple[Question, ...]
    out_of_scope: tuple[OutOfScopePrompt, ...]

    @model_validator(mode="after")
    def _unique_ids(self) -> Self:
        ids = [q.id for q in self.questions] + [p.id for p in self.out_of_scope]
        if len(set(ids)) != len(ids):
            raise ValueError("ids must be unique")
        return self


def load_questions(path: Path = QUESTIONS_FILE) -> QuestionSet:
    return load_file(path, QuestionSet, QuestionsError)
