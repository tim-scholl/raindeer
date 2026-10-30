"""The retrieval eval's questions (task 5.6, ADR-0021) against the recorded Finlex fixtures.

Every accepted section must be in force, unrepealed, on its question's `as_of` in the question's
language, by 5.4's section history over the fixtures, and its quote must be words of that
wording. The loader's refusals are pinned on small files.
"""

import gzip
from datetime import date
from functools import cache
from pathlib import Path

import pytest

from raindeer.corpus.akn import parse_statute
from raindeer.corpus.history import HistoricalWording, StatuteHistory, build_history
from raindeer.corpus.statutes import STATUTES
from raindeer.domain.corpus import Language
from raindeer.evals.corpus_fixtures import fixture_path, read_manifest
from raindeer.evals.retrieval.questions import (
    AcceptedSection,
    Question,
    QuestionsError,
    Tag,
    load_questions,
)

QUESTIONS = load_questions()
# The four benefit and procedure acts most users' questions are about (task 5.6).
MAIN_ACTS = frozenset({"434/2003", "938/2014", "1412/1997", "48/2026"})
FINNISH_COUNT = 30
MINIMUM_SWEDISH = 5
MINIMUM_PAST = 3
# The date the current questions are asked on; a past question is asked before it.
CURRENT = max(q.as_of for q in QUESTIONS.questions)


@cache
def history(statute_id: str, language: Language) -> StatuteHistory:
    versions = read_manifest()["statutes"][statute_id][language]["versions"]
    return build_history(
        parse_statute(
            gzip.decompress(fixture_path(statute_id, language, entry["version"]).read_bytes())
        )
        for entry in versions
    )


def wording(accepted: AcceptedSection, language: Language, day: date) -> HistoricalWording:
    found = history(accepted.statute, language).in_force(accepted.section, day)
    assert isinstance(found, HistoricalWording), (
        f"{accepted.statute} § {accepted.section} ({language}) is not covered on {day}"
    )
    return found


def current_hash(accepted: AcceptedSection, language: Language) -> str | None:
    """The content hash of the wording in force on `CURRENT`; None when there is none."""
    found = history(accepted.statute, language).in_force(accepted.section, CURRENT)
    return found.id.content_hash if isinstance(found, HistoricalWording) else None


def normalised(text: str) -> str:
    return " ".join(text.split())


def cases() -> list[tuple[Question, AcceptedSection]]:
    return [(q, a) for q in QUESTIONS.questions for a in q.accepted]


def case_id(case: tuple[Question, AcceptedSection]) -> str:
    question, accepted = case
    return f"{question.id}-{accepted.statute}-{accepted.section}"


# --- The set as a whole --------------------------------------------------------------------------


def test_thirty_finnish_and_at_least_five_swedish_questions() -> None:
    assert len(QUESTIONS.in_language(Language.FIN)) == FINNISH_COUNT
    assert len(QUESTIONS.in_language(Language.SWE)) >= MINIMUM_SWEDISH


def test_ids_carry_the_language() -> None:
    prefixes = {Language.FIN: "fi-", Language.SWE: "sv-"}
    for question in QUESTIONS.questions:
        assert question.id.startswith(prefixes[question.language]), question.id


def test_every_act_is_asked_about_and_most_questions_are_on_the_main_acts() -> None:
    finnish = QUESTIONS.in_language(Language.FIN)
    asked = frozenset().union(*(q.statutes() for q in finnish))
    assert asked == set(STATUTES)
    on_main = [q for q in finnish if q.statutes() & MAIN_ACTS]
    assert len(on_main) > 2 * len(finnish) // 3


def test_definition_and_cross_act_questions_are_included() -> None:
    finnish = QUESTIONS.in_language(Language.FIN)
    assert any(Tag.DEFINITION in q.tags for q in finnish)
    cross_act = [q for q in finnish if Tag.CROSS_ACT in q.tags]
    assert cross_act
    assert all(len(q.statutes()) > 1 for q in cross_act)
    # The task's cross-act case: an appeal under 938/2014 that hallintolaki also governs.
    assert any(q.statutes() >= {"938/2014", "434/2003"} for q in cross_act)


def test_past_questions_are_asked_when_the_wording_differed() -> None:
    past = [q for q in QUESTIONS.questions if Tag.PAST in q.tags]
    assert len([q for q in past if q.language == Language.FIN]) >= MINIMUM_PAST
    for question in past:
        assert question.as_of < CURRENT, question.id
        changed = [
            a
            for a in question.accepted
            if wording(a, question.language, question.as_of).id.content_hash
            != current_hash(a, question.language)
        ]
        assert changed, f"{question.id}: no accepted section read differently on {question.as_of}"


def test_only_past_questions_are_asked_before_the_current_date() -> None:
    for question in QUESTIONS.questions:
        assert (question.as_of < CURRENT) == (Tag.PAST in question.tags), question.id


# --- Each accepted section -----------------------------------------------------------------------


@pytest.mark.parametrize("case", cases(), ids=case_id)
def test_accepted_section_is_in_force_on_as_of_and_holds_its_quote(
    case: tuple[Question, AcceptedSection],
) -> None:
    question, accepted = case
    found = wording(accepted, question.language, question.as_of)
    assert not found.repealed
    text = normalised(" ".join([found.heading or "", *found.subsections]))
    assert normalised(accepted.quote) in text, f"{question.id}: quote not in {found.label}"


# --- The loader ----------------------------------------------------------------------------------

VALID = """\
version: "TEST"
questions:
  - id: fi-01
    language: fin
    as_of: 2026-10-27
    question: TEST kysymys
    reason: TEST reason
    accepted:
      - {statute: 938/2014, section: "35", quote: TEST}
"""


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "questions.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_loader_reads_a_valid_file(tmp_path: Path) -> None:
    loaded = load_questions(write(tmp_path, VALID))
    assert loaded.questions[0].accepted[0].section == "35"


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (('section: "35"', "section: 35"), "valid string"),
        (("938/2014", "999/2014"), "not in the corpus"),
        (("language: fin", "language: est"), "language"),
        (("    reason: TEST reason\n", ""), "reason"),
        (("quote: TEST", 'quote: " "'), "quote"),
        (("    as_of: 2026-10-27", "    as_of: 2026-10-27\n    extra: 1"), "extra"),
    ],
    ids=["number-section", "unknown-act", "language", "no-reason", "blank-quote", "extra-field"],
)
def test_loader_refuses_malformed_files(
    tmp_path: Path, change: tuple[str, str], problem: str
) -> None:
    with pytest.raises(QuestionsError, match=problem):
        load_questions(write(tmp_path, VALID.replace(*change)))


def test_loader_refuses_repeated_ids(tmp_path: Path) -> None:
    repeated = VALID + VALID.split("questions:\n", 1)[1]
    with pytest.raises(QuestionsError, match="unique"):
        load_questions(write(tmp_path, repeated))


def test_loader_refuses_a_section_accepted_twice(tmp_path: Path) -> None:
    line = '      - {statute: 938/2014, section: "35", quote: TEST}\n'
    with pytest.raises(QuestionsError, match="accepted twice"):
        load_questions(write(tmp_path, VALID + line))


def test_loader_reports_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(QuestionsError, match="cannot read"):
        load_questions(tmp_path / "missing.yaml")
