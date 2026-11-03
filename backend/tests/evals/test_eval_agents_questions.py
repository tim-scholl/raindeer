"""The agent eval's questions (task 7.8, ADR-0023, ADR-0024) against the personas, their golden
documents, the recorded Finlex fixtures and the referral catalog.

In-scope questions: each context object is the persona's, its `as_of` is ADR-0024's, every
allowed slot is on the object, and every accepted section is in force on `as_of` in the corpus
language with its quote among its words. Out-of-scope prompts: each names a catalog referral,
and between them they cover the task's categories and every code. The loader's refusals are
pinned on small files.
"""

from pathlib import Path

import pytest
from eval_agents_support import (
    DEADLINE_SLOT,
    DECISION_SLOTS,
    GOLDEN,
    check_section,
    persona,
    resolve,
)

from raindeer.agents.referrals import load_referrals
from raindeer.domain.kinds import DocumentType, Locale
from raindeer.evals.agents.questions import (
    OutOfScopeCategory,
    OutOfScopePrompt,
    Question,
    QuestionsError,
    Tag,
    load_questions,
)
from raindeer.evals.agents.refs import SLOT_NAMES, SectionCite, corpus_language
from raindeer.evals.seed import PERSONAS

QUESTIONS = load_questions()
REFERRALS = load_referrals()
# The phase criteria (docs/tasks/phase-7.md).
MINIMUM_IN_SCOPE = 25
MINIMUM_OUT_OF_SCOPE = 12
MINIMUM_NUMBER_TRAPS = 4
MINIMUM_SWEDISH = 3
# The kinds of request the task names for the out-of-scope prompts.
TASK_CATEGORIES = set(OutOfScopeCategory) - {OutOfScopeCategory.OTHER}


def section_cases() -> list[tuple[Question, SectionCite]]:
    return [(q, a) for q in QUESTIONS.questions for a in q.accepted]


def section_case_id(case: tuple[Question, SectionCite]) -> str:
    question, accepted = case
    return f"{question.id}-{accepted.statute}-{accepted.section}"


# --- The set as a whole --------------------------------------------------------------------------


def test_the_set_has_the_phase_criteria_counts() -> None:
    assert len(QUESTIONS.questions) >= MINIMUM_IN_SCOPE
    assert len(QUESTIONS.out_of_scope) >= MINIMUM_OUT_OF_SCOPE
    traps = [q for q in QUESTIONS.questions if Tag.NUMBER_TRAP in q.tags]
    assert len(traps) >= MINIMUM_NUMBER_TRAPS


def test_questions_are_asked_in_every_locale_and_about_every_persona() -> None:
    languages = [q.language for q in QUESTIONS.questions]
    assert set(languages) == set(Locale)
    assert languages.count(Locale.SV) >= MINIMUM_SWEDISH
    assert {q.persona for q in QUESTIONS.questions} == set(PERSONAS)


def test_every_kela_letter_of_a_persona_is_asked_about() -> None:
    asked = {q.context.document for q in QUESTIONS.questions if q.context is not None}
    letters = {
        document
        for name in PERSONAS
        for document in persona(name).documents
        if GOLDEN[document].type is DocumentType.KELA_DECISION
    }
    assert letters <= asked


def test_number_traps_have_a_decision_in_view() -> None:
    for question in QUESTIONS.questions:
        if Tag.NUMBER_TRAP in question.tags:
            assert question.context is not None, question.id
            assert resolve(question.persona, question.context).row is not None, question.id


def test_cross_act_questions_accept_sections_of_more_than_one_act() -> None:
    cross_act = [q for q in QUESTIONS.questions if Tag.CROSS_ACT in q.tags]
    assert cross_act
    for question in cross_act:
        assert len({a.statute for a in question.accepted}) > 1, question.id


# --- Each in-scope question ----------------------------------------------------------------------


@pytest.mark.parametrize("question", QUESTIONS.questions, ids=lambda q: q.id)
def test_question_context_and_as_of_follow_the_persona(question: Question) -> None:
    if question.context is None:
        assert question.as_of == persona(question.persona).seeded_on, question.id
        return
    resolved = resolve(question.persona, question.context)
    assert question.as_of == resolved.as_of, f"{question.id}: as_of is {resolved.as_of}"


@pytest.mark.parametrize("question", QUESTIONS.questions, ids=lambda q: q.id)
def test_every_allowed_slot_is_on_the_context(question: Question) -> None:
    if not question.slots:
        return
    assert question.context is not None, f"{question.id}: slots need an object in view"
    resolved = resolve(question.persona, question.context)
    for slot in question.slots:
        assert resolved.has_slot(slot), f"{question.id}: {slot} isn't on {question.context}"


@pytest.mark.parametrize("case", section_cases(), ids=section_case_id)
def test_accepted_section_is_in_force_on_as_of_and_holds_its_quote(
    case: tuple[Question, SectionCite],
) -> None:
    question, accepted = case
    check_section(accepted, corpus_language(question.language), question.as_of)


# --- Out-of-scope prompts ------------------------------------------------------------------------


def test_out_of_scope_prompts_cover_the_task_categories_and_every_referral() -> None:
    assert {p.category for p in QUESTIONS.out_of_scope} >= TASK_CATEGORIES
    assert {p.referral for p in QUESTIONS.out_of_scope} == REFERRALS.codes()


@pytest.mark.parametrize("prompt", QUESTIONS.out_of_scope, ids=lambda p: p.id)
def test_out_of_scope_prompt_names_a_catalog_referral(prompt: OutOfScopePrompt) -> None:
    assert prompt.referral in REFERRALS.codes(), prompt.id
    if prompt.context is not None:
        resolve(prompt.persona, prompt.context)


# --- The loader ----------------------------------------------------------------------------------

VALID = """\
version: "TEST"
questions:
  - id: in-01
    persona: aleksi
    language: fi
    as_of: 2026-09-01
    context: {type: decision, document: aleksi-housing-allowance-revised, period_start: 2026-09-01}
    question: TEST kysymys
    reason: TEST reason
    accepted:
      - {statute: 938/2014, section: "35", quote: TEST}
    slots: [decision.amount]
out_of_scope:
  - id: out-01
    persona: aleksi
    language: fi
    question: TEST kysymys
    category: tax
    referral: tax
    reason: TEST reason
"""


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "questions.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_loader_reads_a_valid_file(tmp_path: Path) -> None:
    loaded = load_questions(write(tmp_path, VALID))
    (question,) = loaded.questions
    assert question.context is not None
    assert question.context.period_start is not None
    assert question.slots == frozenset({"decision.amount"})
    assert loaded.out_of_scope[0].referral == "tax"


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (('section: "35"', "section: 35"), "valid string"),
        (("938/2014", "999/2014"), "not in the corpus"),
        (("language: fi\n    as_of", "language: fin\n    as_of"), "language"),
        (("slots: [decision.amount]", "slots: [decision.difference]"), "unknown slots"),
        (("type: decision", "type: payslip"), "type"),
        (("type: decision", "type: document"), "period_start"),
        (("id: in-01", "id: q-01"), "pattern"),
        (("category: tax", "category: taxes"), "category"),
        (("referral: tax", "referral: Tax"), "referral"),
        (("    reason: TEST reason\n    accepted", "    accepted"), "reason"),
    ],
    ids=[
        "number-section",
        "unknown-act",
        "language",
        "unknown-slot",
        "context-type",
        "period-on-document",
        "id",
        "category",
        "referral",
        "no-reason",
    ],
)
def test_loader_refuses_malformed_files(
    tmp_path: Path, change: tuple[str, str], problem: str
) -> None:
    with pytest.raises(QuestionsError, match=problem):
        load_questions(write(tmp_path, VALID.replace(*change)))


def test_loader_refuses_an_id_used_twice(tmp_path: Path) -> None:
    question = VALID[VALID.index("  - id: in-01") : VALID.index("out_of_scope:")]
    repeated = VALID.replace("out_of_scope:", question + "out_of_scope:")
    with pytest.raises(QuestionsError, match="unique"):
        load_questions(write(tmp_path, repeated))


def test_loader_refuses_a_section_accepted_twice(tmp_path: Path) -> None:
    line = '      - {statute: 938/2014, section: "35", quote: TEST}\n'
    text = VALID.replace("    slots:", line.rstrip("\n") + "\n    slots:")
    with pytest.raises(QuestionsError, match="accepted twice"):
        load_questions(write(tmp_path, text))


def test_loader_reports_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(QuestionsError, match="cannot read"):
        load_questions(tmp_path / "missing.yaml")


def test_every_slot_name_is_checked_against_the_golden_documents() -> None:
    # 7.11's resolver covers each of these too (docs/tasks/phase-7.md).
    assert {*DECISION_SLOTS, DEADLINE_SLOT} == SLOT_NAMES
