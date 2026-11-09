"""The owner's rating of recorded answers (task 7.16b): the eval picks a sample of in-scope answers,
writes them claim by claim with their sources to a sheet the owner fills in, and reads the ratings
back into the `owner_rated_supported` gate while the recording is unchanged."""

from dataclasses import replace
from datetime import date
from pathlib import Path
from uuid import uuid4

import pytest
from test_eval_agents_metrics import LABELS_AS_VERDICTS, _claims, _decision

from raindeer.agents.claims import RunEvidence, SlotSources, resolve_slot
from raindeer.agents.tools import ToolOutput
from raindeer.corpus.tools import Passage
from raindeer.domain.claims import (
    Claim,
    ClaimKind,
    ObjectCitation,
    SectionCitation,
    ShownClaim,
    TextRun,
    ValueSlot,
)
from raindeer.domain.corpus import Language
from raindeer.domain.kinds import Locale
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.evals.agents.metrics import compute
from raindeer.evals.agents.outcomes import fingerprint
from raindeer.evals.agents.questions import QuestionSet, load_questions
from raindeer.evals.agents.rating import (
    Rating,
    RatingError,
    RatingSheet,
    read_sheet,
    sample,
    score,
    sheet_of,
    write_sheet,
)
from raindeer.evals.agents.runs import AgentRun, EvalRuns, RunKind, ShownRun
from raindeer.evals.agents.suite import load_suite
from raindeer.security.pii import redact

AS_OF = date(2026, 9, 1)
QUESTIONS = load_questions()


def _passage() -> Passage:
    return Passage(
        section_version_id=uuid4(),
        statute_id="938/2014",
        section_key="35",
        label="35 §",
        heading="TEST Muutoksenhaku",
        subsections=("TEST Valituskirjelmä toimitetaan Kansaneläkelaitokselle.", "TEST Toinen."),
        valid_from=date(2015, 1, 1),
        valid_to=None,
        repealed=False,
    )


def _answer(id: str, words: str = "TEST Valitus toimitetaan Kelalle.") -> ShownRun:
    """An answer with a legal claim citing § 35 and a case claim naming the appeal period."""
    evidence = RunEvidence(as_of=AS_OF, language=Language.FIN)
    found = _passage()
    evidence.add(ToolOutput(text=redact("{}"), passages=(found,)))
    decision = _decision()
    ref = ObjectRef(type=ObjectType.DECISION, id=decision.id)
    evidence.add(ToolOutput(text=redact('{"benefit": "housing_allowance"}'), objects=(ref,)))
    sources = SlotSources(decisions={decision.id: decision}, deadlines={})
    slot = ValueSlot(slot="decision.appeal.period_days", ref=decision.id)
    resolved = resolve_slot(slot, sources)
    assert resolved is not None
    legal = Claim(
        kind=ClaimKind.LEGAL,
        parts=(TextRun(text=words),),
        citations=(SectionCitation(section_version_id=found.section_version_id),),
    )
    case = Claim(
        kind=ClaimKind.CASE,
        parts=(TextRun(text="TEST Valitusaika on "), slot, TextRun(text=" päivää.")),
        citations=(ObjectCitation(object=ref),),
    )
    run = AgentRun(
        evidence=evidence,
        claims=(ShownClaim(claim=legal), ShownClaim(claim=case, slots=(resolved,))),
    )
    return ShownRun(id, RunKind.ANSWER, Locale.FI, run, sources, {})


def _runs(*shown: ShownRun) -> EvalRuns:
    return EvalRuns(shown=shown, verdicts={})


def _rated(sheet: RatingSheet, *ratings: Rating) -> RatingSheet:
    """Every claim of the sheet rated, in order, with `ratings` repeated."""
    answers = []
    position = 0
    for answer in sheet.answers:
        claims = []
        for claim in answer.claims:
            claims.append(claim.model_copy(update={"rating": ratings[position % len(ratings)]}))
            position += 1
        answers.append(answer.model_copy(update={"claims": tuple(claims)}))
    return sheet.model_copy(update={"answers": tuple(answers)})


# --- the sample ----------------------------------------------------------------------------------


def test_the_sample_takes_in_scope_answers_that_showed_claims() -> None:
    in_02 = _answer("in-02")
    failed = replace(in_02, run=AgentRun(evidence=in_02.run.evidence, failure="agent_failed"))
    referred = replace(_answer("out-04"), run=replace(_answer("out-04").run, referral="x"))
    explained = replace(_answer("explain:aleksi"), kind=RunKind.EXPLANATION)
    shown = (_answer("in-01"), failed, referred, explained, _answer("in-03"))

    picked = sample(QUESTIONS, _runs(*shown), size=20)

    assert [s.id for s in picked] == ["in-01", "in-03"]


def test_the_sample_is_the_same_on_every_run_and_sorted_by_id() -> None:
    shown = tuple(_answer(q.id) for q in QUESTIONS.questions)

    first = [s.id for s in sample(QUESTIONS, _runs(*shown), size=5)]
    again = [s.id for s in sample(QUESTIONS, _runs(*reversed(shown)), size=5)]

    assert first == again == sorted(first)
    assert len(first) == 5
    # Picked by a hash of the id, not the first five.
    assert first != [q.id for q in QUESTIONS.questions[:5]]


# --- the sheet -----------------------------------------------------------------------------------


def test_the_sheet_shows_each_claim_with_its_values_and_sources_unrated() -> None:
    shown = _answer("in-01")

    sheet = sheet_of("v1", QUESTIONS, (shown,))

    (answer,) = sheet.answers
    question = next(q for q in QUESTIONS.questions if q.id == "in-01")
    assert answer.question == question.question
    assert answer.fingerprint == fingerprint(shown)
    legal, case = answer.claims
    assert legal.text == "TEST Valitus toimitetaan Kelalle."
    assert legal.cites == ("938/2014 35 §",)
    # A slot shows the stored value it resolved to, marked as a slot.
    assert case.text == "TEST Valitusaika on [30] päivää."
    assert case.cites == ("decision 1",)
    assert all(claim.rating is None for claim in answer.claims)
    section = answer.sources["938/2014 35 §"]
    assert "TEST Muutoksenhaku" in section
    assert "TEST Valituskirjelmä toimitetaan Kansaneläkelaitokselle." in section
    assert "housing_allowance" in answer.sources["decision 1"]


def test_ratings_of_an_unchanged_answer_carry_over_to_a_new_sheet() -> None:
    kept, changed = _answer("in-01"), _answer("in-03")
    rated = _rated(sheet_of("v1", QUESTIONS, (kept, changed)), Rating.SUPPORTED)

    again = sheet_of(
        "v1", QUESTIONS, (kept, _answer("in-03", "TEST Toisin sanottu.")), previous=rated
    )

    assert [c.rating for c in again.answers[0].claims] == [Rating.SUPPORTED] * 2
    assert [c.rating for c in again.answers[1].claims] == [None, None]


def test_the_sheet_reads_back_as_written(tmp_path: Path) -> None:
    path = tmp_path / "owner-rating.yaml"
    sheet = _rated(sheet_of("v1", QUESTIONS, (_answer("in-01"),)), Rating.PARTLY)

    write_sheet(path, sheet)

    assert path.read_text(encoding="utf-8").startswith("# TEST")
    assert read_sheet(path) == sheet
    assert read_sheet(tmp_path / "missing.yaml") is None


def test_a_malformed_sheet_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "owner-rating.yaml"
    sheet = sheet_of("v1", QUESTIONS, (_answer("in-01"),))
    write_sheet(path, sheet)
    path.write_text(path.read_text(encoding="utf-8").replace("rating: null", "rating: maybe", 1))

    with pytest.raises(RatingError, match="rating"):
        read_sheet(path)


# --- the score -----------------------------------------------------------------------------------


def test_the_score_is_the_share_of_rated_claims_the_owner_calls_supported() -> None:
    shown = (_answer("in-01"), _answer("in-03"))
    sheet = _rated(sheet_of("v1", QUESTIONS, shown), Rating.SUPPORTED, Rating.PARTLY)

    rating = score(sheet, shown)

    # A partly supported claim counts as not supported.
    assert (rating.claims, rating.supported, rating.value) == (4, 2, 0.5)
    assert rating.answers == 2
    assert rating.unrated == 0 and rating.stale == ()


def test_no_score_while_a_claim_is_unrated_or_an_answer_changed() -> None:
    shown = (_answer("in-01"), _answer("in-03"))
    sheet = _rated(sheet_of("v1", QUESTIONS, shown), Rating.SUPPORTED)
    unrated = sheet.model_copy(
        update={"answers": (sheet_of("v1", QUESTIONS, shown[:1]).answers[0], sheet.answers[1])}
    )
    changed = (shown[0], _answer("in-03", "TEST Toisin sanottu."))

    assert score(None, shown).value is None
    assert score(unrated, shown).unrated == 2
    assert score(unrated, shown).value is None
    assert score(sheet, changed).stale == ("in-03",)
    assert score(sheet, changed).value is None
    # An answer rated but no longer in the sample is stale too.
    assert score(sheet, shown[:1]).stale == ("in-03",)


def test_the_gate_takes_the_owners_rating() -> None:
    shown = (_answer("in-01"), _answer("in-03"))
    sheet = _rated(sheet_of("v1", QUESTIONS, shown), Rating.SUPPORTED)
    questions = QuestionSet(
        version="test",
        questions=tuple(q for q in QUESTIONS.questions if q.id in ("in-01", "in-03")),
        out_of_scope=(),
    )
    runs = EvalRuns(shown=shown, verdicts=LABELS_AS_VERDICTS)

    rated = compute(load_suite(), questions, _claims(), runs, owner_rating=score(sheet, shown))
    unrated = compute(load_suite(), questions, _claims(), runs)

    gate = rated.gate("owner_rated_supported")
    assert (gate.value, gate.passed) == (1.0, True)
    assert rated.owner_rating is not None and rated.owner_rating.claims == 4
    assert unrated.gate("owner_rated_supported").passed is None


def test_an_answer_whose_claims_were_removed_from_the_sheet_is_stale() -> None:
    # Deleting a rated claim must not lift the score: the sheet answers for every shown claim.
    shown = (_answer("in-01"), _answer("in-03"))
    sheet = _rated(sheet_of("v1", QUESTIONS, shown), Rating.SUPPORTED)
    shorter = sheet.answers[1].model_copy(update={"claims": sheet.answers[1].claims[:1]})
    cut = sheet.model_copy(update={"answers": (sheet.answers[0], shorter)})

    rating = score(cut, shown)

    assert rating.stale == ("in-03",)
    assert rating.value is None


def test_a_sheet_naming_an_answer_twice_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "owner-rating.yaml"
    sheet = sheet_of("v1", QUESTIONS, (_answer("in-01"),))
    write_sheet(path, sheet.model_copy(update={"answers": sheet.answers * 2}))

    with pytest.raises(RatingError, match="unique"):
        read_sheet(path)
