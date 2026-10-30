"""Section history and validity (`corpus.history`, task 5.4, ADR-0020 and its 2026-10-27 amendment).

Hand-built versions (texts marked TEST) pin each rule; the table-driven cases in `cases/*.yaml`
check dates against the recorded Finlex fixtures, each with its derivation from `amendedBy`; the
consistency check runs over every fixture and its result per act is pinned, so a new
disagreement fails here. Hypothesis checks the invariants on generated and recorded histories.
"""

import gzip
import random
from collections.abc import Sequence
from datetime import date, timedelta
from functools import cache
from itertools import pairwise
from pathlib import Path

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import BaseModel, ConfigDict

from raindeer.corpus.akn import Amendment, ParsedSection, ParsedStatute, parse_statute
from raindeer.corpus.history import (
    NOT_COVERED,
    DisagreementKind,
    HistoricalWording,
    HistoryError,
    StatuteHistory,
    UnplacedReason,
    build_history,
    check_consistency,
    content_hash,
    flag_across_languages,
)
from raindeer.domain.corpus import Language, statute_of_version
from raindeer.evals.corpus_fixtures import fixture_path, read_manifest

CASES_DIR = Path(__file__).parent / "cases"
MINIMUM_CASES = 15
MANIFEST = read_manifest()
ACTS = [
    (statute_id, Language(language))
    for statute_id, languages in MANIFEST["statutes"].items()
    for language in languages
]


@cache
def recorded(statute_id: str, language: Language) -> tuple[ParsedStatute, ...]:
    versions = MANIFEST["statutes"][statute_id][language]["versions"]
    return tuple(
        parse_statute(
            gzip.decompress(fixture_path(statute_id, language, entry["version"]).read_bytes())
        )
        for entry in versions
    )


@cache
def recorded_history(statute_id: str, language: Language) -> StatuteHistory:
    return build_history(recorded(statute_id, language))


# --- Hand-built versions -------------------------------------------------------------------------

ENACTED = date(2015, 1, 1)


def section(
    key: str = "1",
    text: str = "TEST wording",
    original_version: str = "original",
    parts: Sequence[str] = (),
    pending_from: date | None = None,
    temporary: tuple[date, date] | None = None,
    repealed: bool = False,
    unread: bool = False,
) -> ParsedSection:
    return ParsedSection(
        key=key,
        label=f"{key} §",
        eid=f"sec_{key}",
        original_version=original_version,
        part_versions=frozenset(parts),
        chapter_label=None,
        chapter_heading=None,
        heading="TEST heading",
        subsections=(text,),
        refs=(),
        notes=(),
        pending_from=pending_from,
        temporary_from=temporary[0] if temporary else None,
        temporary_to=temporary[1] if temporary else None,
        validity_unread=unread,
        repealed=repealed,
    )


def act(version: str, in_force: date | None, until: date | None = None) -> Amendment:
    return Amendment(
        statute_id=statute_of_version(version),
        version_number=version,
        entry_into_force=in_force,
        in_force_until=until,
        entry_into_force_note=None,
        note=None,
    )


def version(
    number: str,
    sections: Sequence[ParsedSection],
    amended_by: Sequence[Amendment] = (),
    entry_into_force: date | None = ENACTED,
    note: str | None = None,
    statute_id: str = "938/2014",
    language: Language = Language.FIN,
) -> ParsedStatute:
    return ParsedStatute(
        statute_id=statute_id,
        title="TEST act",
        language=language,
        version_number=number,
        date_consolidated=None,
        entry_into_force=entry_into_force,
        entry_into_force_note=note,
        amended_by=tuple(amended_by),
        repeals=(),
        numbered_by_chapter=False,
        sections=tuple(sections),
    )


def only(history: StatuteHistory, key: str = "1") -> HistoricalWording:
    (wording,) = history.of(key)
    return wording


def in_force(history: StatuteHistory, key: str, day: date) -> HistoricalWording:
    found = history.in_force(key, day)
    assert found is not NOT_COVERED, f"{key} not covered on {day}"
    assert isinstance(found, HistoricalWording)
    return found


ACT_A = act("20160100", date(2016, 7, 1))
ACT_B = act("20170200", date(2018, 1, 1))


def test_an_unchanged_section_is_valid_from_the_acts_entry_into_force() -> None:
    history = build_history([version("20160100", [section()], [ACT_A])])
    wording = only(history)
    assert (wording.valid_from, wording.valid_to) == (ENACTED, None)
    assert not wording.validity_uncertain
    assert history.in_force("1", ENACTED - timedelta(days=1)) is NOT_COVERED


def test_an_amended_section_closes_the_earlier_wording() -> None:
    history = build_history(
        [
            version("20160100", [section()], [ACT_A]),
            version(
                "20170200", [section(text="TEST new", original_version="20170200")], [ACT_A, ACT_B]
            ),
        ]
    )
    old, new = history.of("1")
    assert (old.valid_from, old.valid_to) == (ENACTED, date(2018, 1, 1))
    assert (new.valid_from, new.valid_to) == (date(2018, 1, 1), None)
    assert in_force(history, "1", date(2017, 12, 31)) == old
    assert in_force(history, "1", date(2018, 1, 1)) == new


def test_a_part_amendment_dates_the_section_by_the_latest_act() -> None:
    # The section stays `original` when only a subsection changes (5.3 notes).
    history = build_history(
        [version("20170200", [section(parts=["20160100", "20170200"])], [ACT_A, ACT_B])]
    )
    assert only(history).valid_from == date(2018, 1, 1)


def test_a_pending_note_date_wins_over_the_acts_entry_into_force() -> None:
    staggered = section(text="TEST new", original_version="20170200", pending_from=date(2018, 3, 1))
    history = build_history(
        [
            version("20170200", [section(), staggered], [ACT_B]),
            # A later version drops the note; the wording keeps the note's date.
            version("20180300", [section(text="TEST new", original_version="20170200")], [ACT_B]),
        ]
    )
    old, new = history.of("1")
    assert old.valid_to == new.valid_from == date(2018, 3, 1)


def test_a_staggered_note_on_the_act_dates_the_section_it_names() -> None:
    history = build_history(
        [version("20160100", [section("1"), section("2")], [ACT_A], note="2 § 1.9.2015")]
    )
    assert only(history, "1").valid_from == ENACTED
    assert only(history, "2").valid_from == date(2015, 9, 1)


def test_an_unreadable_staggered_note_flags_the_acts_wordings() -> None:
    history = build_history(
        [version("20160100", [section()], [ACT_A], note="TEST osittain myöhemmin")]
    )
    assert only(history).validity_uncertain


def test_a_temporary_wording_overlays_the_permanent_one() -> None:
    period = (date(2016, 7, 1), date(2016, 12, 31))
    temporary = section(text="TEST temporary", parts=["20160100"], temporary=period)
    history = build_history(
        [version("20160100", [section(), temporary], [act("20160100", *period)])]
    )
    permanent, overlay = history.of("1")
    assert (permanent.valid_from, permanent.valid_to, permanent.temporary) == (ENACTED, None, False)
    assert (overlay.valid_from, overlay.valid_to, overlay.temporary) == (
        date(2016, 7, 1),
        date(2017, 1, 1),
        True,
    )
    assert in_force(history, "1", date(2016, 6, 30)) == permanent
    assert in_force(history, "1", date(2016, 12, 31)) == overlay
    assert in_force(history, "1", date(2017, 1, 1)) == permanent


def test_two_temporary_wordings_in_one_period_follow_each_other() -> None:
    period = (date(2016, 7, 1), date(2019, 6, 30))
    first = section(text="TEST temporary", parts=["20160100"], temporary=period)
    second = section(text="TEST temporary 2", parts=["20160100", "20170200"], temporary=period)
    history = build_history(
        [
            version("20160100", [section(), first], [act("20160100", *period)]),
            version("20170200", [section(), second], [act("20160100", *period), ACT_B]),
        ]
    )
    _, one, two = history.of("1")
    assert (one.valid_from, one.valid_to) == (date(2016, 7, 1), date(2018, 1, 1))
    assert (two.valid_from, two.valid_to) == (date(2018, 1, 1), date(2019, 7, 1))


def test_a_temporary_wording_that_starts_after_its_period_is_unplaced() -> None:
    period = (date(2016, 7, 1), date(2016, 12, 31))
    late = section(text="TEST temporary", parts=["20170200"], temporary=period)
    history = build_history(
        [version("20170200", [section(), late], [act("20160100", *period), ACT_B])]
    )
    assert [w.temporary for w in history.of("1")] == [False]
    (unplaced,) = history.unplaced
    assert unplaced.reason is UnplacedReason.EMPTY_PERIOD
    assert unplaced.id.content_hash == content_hash(late)


def test_a_same_date_tie_goes_to_the_wording_in_the_latest_version() -> None:
    # A Finlex text correction: same acts, same dates, different words.
    history = build_history(
        [
            version("20160100", [section(text="TEST typo")], [ACT_A]),
            version("20170200", [section(text="TEST fixed")], [ACT_A, ACT_B]),
        ]
    )
    winner = in_force(history, "1", ENACTED)
    assert winner.subsections == ("TEST fixed",)
    (loser,) = [w for w in history.of("1") if w.superseded_by is not None]
    assert loser.superseded_by == winner.id
    assert (loser.valid_from, loser.valid_to) == (winner.valid_from, winner.valid_to)
    assert not loser.in_force_on(ENACTED)


def test_within_one_version_the_wording_finlex_shows_first_wins_a_tie() -> None:
    # 1412/1997 § 14e: 815/2015 adds it, 299/2016 replaces it, both from 1.1.2017.
    added = act("20160100", date(2017, 1, 1))
    replaced = act("20170200", date(2017, 1, 1))
    newer = section(text="TEST newer", original_version="20170200", pending_from=date(2017, 1, 1))
    older = section(text="TEST older", original_version="20160100", pending_from=date(2017, 1, 1))
    history = build_history([version("20170200", [newer, older], [added, replaced])])
    assert in_force(history, "1", date(2017, 1, 1)).subsections == ("TEST newer",)


def test_a_wording_without_any_date_falls_back_to_its_first_version() -> None:
    history = build_history(
        [
            version(
                "20160100", [section(original_version="19380211")], [ACT_A, act("19380211", None)]
            )
        ]
    )
    wording = only(history)
    assert (wording.valid_from, wording.validity_uncertain) == (date(2016, 7, 1), True)


def test_a_wording_with_no_date_at_all_is_unplaced() -> None:
    history = build_history(
        [version("20160100", [section()], [act("20160100", None)], entry_into_force=None)]
    )
    assert history.of("1") == ()
    assert [u.reason for u in history.unplaced] == [UnplacedReason.NO_DATE]


def test_a_repeal_is_a_wording_of_its_own() -> None:
    marker = section(text="1 § on kumottu L:lla TEST.", original_version="20170200", repealed=True)
    history = build_history(
        [version("20160100", [section()], [ACT_A]), version("20170200", [marker], [ACT_B])]
    )
    assert in_force(history, "1", date(2018, 1, 1)).repealed
    assert history.of("1")[0].valid_to == date(2018, 1, 1)


def test_a_validity_note_left_in_the_text_flags_the_wording() -> None:
    # 1412/1997 fin § 24: 5.3 leaves "3 momentti on kumottu …, joka tulee voimaan …" as text.
    noted = "3 momentti on kumottu L:lla 1.12.2017/200, joka tulee voimaan 1.1.2018. Aiempi"
    history = build_history([version("20160100", [section(text=noted)], [ACT_A])])
    assert only(history).validity_uncertain
    # A repealed part's own marker is text, kept so positions keep their numbers.
    marker = "3 momentti on kumottu L:lla 1.12.2017/200."
    history = build_history([version("20160100", [section(text=marker)], [ACT_A])])
    assert not only(history).validity_uncertain


def test_two_versions_giving_an_act_different_dates_flag_its_wordings() -> None:
    changed = section(text="TEST new", original_version="20170200")
    history = build_history(
        [
            version("20170200", [changed], [ACT_B]),
            version("20180300", [changed], [act("20170200", date(2018, 2, 1))]),
        ]
    )
    wording = only(history)
    # The newest version's date wins.
    assert (wording.valid_from, wording.validity_uncertain) == (date(2018, 2, 1), True)


def test_the_same_words_shown_as_temporary_and_permanent_are_read_as_permanent() -> None:
    period = (date(2016, 7, 1), date(2016, 12, 31))
    words = section(text="TEST same", parts=["20160100"])
    history = build_history(
        [
            version(
                "20160100",
                [section(), words.evolve(temporary_from=period[0], temporary_to=period[1])],
                [act("20160100", *period)],
            ),
            version("20170200", [words], [act("20160100", *period), ACT_B]),
        ]
    )
    (same,) = [w for w in history.of("1") if w.subsections == ("TEST same",)]
    assert (same.temporary, same.validity_uncertain, same.valid_to) == (False, True, None)


def test_the_enacted_texts_own_number_is_the_statutes_entry_into_force() -> None:
    # 48/2026 states its enacted text as `20260048`; a part may carry that number.
    history = build_history([version("20160100", [section(parts=["20140938"])], [ACT_A])])
    assert only(history).valid_from == ENACTED


def test_the_fallback_uses_the_first_version_with_a_date() -> None:
    undated = act("20160100", None)
    history = build_history(
        [
            version("20160100", [section(original_version="19380211")], [undated]),
            version("20170200", [section(original_version="19380211")], [undated, ACT_B]),
        ]
    )
    assert only(history).valid_from == date(2018, 1, 1)


def test_an_unread_validity_note_flags_the_wording() -> None:
    history = build_history([version("20160100", [section(unread=True)], [ACT_A])])
    assert only(history).validity_uncertain


def test_sources_list_every_version_that_shows_a_wording() -> None:
    history = build_history(
        [version("20160100", [section()], [ACT_A]), version("20170200", [section()], [ACT_B])]
    )
    assert [s.version_number for s in only(history).sources] == ["20160100", "20170200"]


def test_the_order_of_the_versions_given_does_not_matter() -> None:
    versions = [
        version("20160100", [section()], [ACT_A]),
        version("20170200", [section(text="TEST new", original_version="20170200")], [ACT_B]),
    ]
    assert build_history(versions) == build_history(versions[::-1])


@pytest.mark.parametrize(
    "versions",
    [
        [],
        [version("20160100", [section()]), version("20160100", [section()])],
        [version("20160100", [section()]), version("20170200", [section()], statute_id="13/2003")],
        [version("20160100", [section()]), version("20170200", [section()], language=Language.SWE)],
    ],
    ids=["none", "duplicate", "two statutes", "two languages"],
)
def test_versions_of_one_statute_and_language_only(versions: list[ParsedStatute]) -> None:
    with pytest.raises(HistoryError):
        build_history(versions)


def test_the_content_hash_covers_heading_text_and_repeal() -> None:
    base = section()
    assert content_hash(base) != content_hash(section(text="TEST other"))
    assert content_hash(base) != content_hash(base.evolve(heading="TEST other heading"))
    assert content_hash(base) != content_hash(base.evolve(repealed=True))
    assert content_hash(base) == content_hash(base.evolve(eid="sec_99", notes=("TEST note",)))


def test_a_repeal_marker_shown_as_original_is_dated_by_the_act_it_names() -> None:
    # 1412/1997 fin shows "5 c § on kumottu L:lla 26.6.2015/815." as `original` for years.
    marker = section(text="1 § on kumottu L:lla 1.12.2017/200.", repealed=True)
    history = build_history(
        [version("20160100", [section()], [ACT_A]), version("20170200", [marker], [ACT_B])]
    )
    repeal = in_force(history, "1", date(2018, 1, 1))
    assert (repeal.id.original_version, repeal.valid_from) == ("original", date(2018, 1, 1))
    assert repeal.validity_uncertain
    assert in_force(history, "1", date(2017, 12, 31)).subsections == ("TEST wording",)


def test_the_same_words_with_other_part_versions_are_dated_by_the_newest_version() -> None:
    # 1412/1997 fin § 1: Finlex drops a part's version for a few versions, then restores it.
    history = build_history(
        [
            version("20160100", [section(parts=["20160100"])], [ACT_A]),
            version("20170200", [section(parts=["20160100", "20170200"])], [ACT_A, ACT_B]),
        ]
    )
    wording = only(history)
    assert (wording.valid_from, wording.validity_uncertain) == (date(2018, 1, 1), True)


TEMPORARY_ACT = act("20160100", date(2016, 7, 1), until=date(2016, 12, 31))


def test_a_permanent_wording_carrying_a_temporary_act_is_flagged() -> None:
    # 1412/1997 § 9 from 1.1.2023 carries 1228/2022's part, an act in force for 2023 only (rule A,
    # owner's 5.4 sign-off).
    carrying = section(text="TEST after", original_version="20170200", parts=["20160100"])
    history = build_history(
        [
            version("20160100", [section()], [TEMPORARY_ACT]),
            version("20170200", [carrying], [TEMPORARY_ACT, ACT_B]),
        ]
    )
    flagged = in_force(history, "1", date(2018, 1, 1))
    assert (flagged.temporary, flagged.validity_uncertain) == (False, True)
    assert not in_force(history, "1", date(2017, 1, 1)).validity_uncertain


def test_a_permanent_wording_named_after_a_temporary_act_is_flagged() -> None:
    named = section(text="TEST named", original_version="20160100")
    history = build_history([version("20160100", [named], [TEMPORARY_ACT])])
    assert only(history).validity_uncertain


def test_a_temporary_wording_of_a_temporary_act_is_not_flagged_for_it() -> None:
    period = (date(2016, 7, 1), date(2016, 12, 31))
    overlay = section(text="TEST overlay", parts=["20160100"], temporary=period)
    history = build_history([version("20160100", [section(), overlay], [TEMPORARY_ACT])])
    running = in_force(history, "1", date(2016, 8, 1))
    assert (running.temporary, running.validity_uncertain) == (True, False)


# --- Finnish and Swedish together --------------------------------------------------------------


def bilingual(
    fin: Sequence[ParsedSection], swe: Sequence[ParsedSection]
) -> tuple[StatuteHistory, StatuteHistory]:
    amended = [ACT_A, ACT_B]
    return (
        build_history([version("20170200", fin, amended)]),
        build_history([version("20170200", swe, amended, language=Language.SWE)]),
    )


def test_wordings_of_the_same_newest_act_in_both_languages_are_not_flagged() -> None:
    # Swedish lists an older part Finnish doesn't (1412/1997 § 9 and 1218/2005): same newest act.
    fin, swe = bilingual(
        [section(parts=["20170200"])], [section(text="TEST sv", parts=["20160100", "20170200"])]
    )
    checked = flag_across_languages(fin, swe)
    assert checked.differences == ()
    assert (checked.fin, checked.swe) == (fin, swe)


def test_wordings_of_different_acts_on_one_day_flag_both_languages() -> None:
    # 1412/1997 § 27 b: Finnish serves 1106/2024's wording, Swedish 847/2024's (rule B).
    fin, swe = bilingual(
        [section(), section(key="2", parts=["20170200"])],
        [section(text="TEST sv"), section(key="2", text="TEST sv", parts=["20160100"])],
    )
    checked = flag_across_languages(fin, swe)
    (difference,) = checked.differences
    assert (difference.key, difference.day) == ("2", date(2018, 1, 1))
    assert (difference.fin, difference.swe) == (fin.of("2")[0].id, swe.of("2")[0].id)
    assert (difference.fin_act, difference.swe_act) == ("20170200", "20160100")
    assert [w.validity_uncertain for w in checked.fin.of("2") + checked.swe.of("2")] == [True] * 2
    assert not checked.fin.of("1")[0].validity_uncertain
    assert not checked.swe.of("1")[0].validity_uncertain


def test_the_languages_are_compared_on_every_day_either_changes() -> None:
    # Swedish lacks the amendment: the languages agree until 1.1.2018, then differ.
    fin = build_history(
        [
            version("20160100", [section()], [ACT_A]),
            version("20170200", [section(text="TEST new", original_version="20170200")], [ACT_B]),
        ]
    )
    swe = build_history(
        [version("20160100", [section(text="TEST sv")], [ACT_A], language=Language.SWE)]
    )
    checked = flag_across_languages(fin, swe)
    assert [(d.key, d.day) for d in checked.differences] == [("1", date(2018, 1, 1))]
    assert [w.validity_uncertain for w in checked.fin.of("1")] == [False, True]
    assert [w.validity_uncertain for w in checked.swe.of("1")] == [True]


def test_the_enacted_texts_own_number_is_the_original_act_across_languages() -> None:
    fin, swe = bilingual([section(parts=["20140938"])], [section(text="TEST sv")])
    assert flag_across_languages(fin, swe).differences == ()


def test_the_cross_language_check_needs_one_statute_in_fin_and_swe() -> None:
    fin, swe = bilingual([section()], [section(text="TEST sv")])
    with pytest.raises(HistoryError):
        flag_across_languages(swe, fin)
    other = build_history(
        [version("20160100", [section()], [ACT_A], statute_id="13/2003", language=Language.SWE)]
    )
    with pytest.raises(HistoryError):
        flag_across_languages(fin, other)


# --- The consistency check ---------------------------------------------------------------------


def test_a_version_that_agrees_with_its_history_has_no_disagreements() -> None:
    report = check_consistency(
        [
            version("20160100", [section()], [ACT_A]),
            version(
                "20170200", [section(text="TEST new", original_version="20170200")], [ACT_A, ACT_B]
            ),
        ]
    )
    assert report.disagreements == ()
    assert report.checked == 2


def test_a_version_showing_a_wording_before_its_act_takes_effect_disagrees() -> None:
    # Published after an act that takes effect later than this version's own act.
    early = act("20170300", date(2017, 3, 1))
    report = check_consistency(
        [
            version("20160100", [section()], [ACT_A]),
            version("20170200", [section(text="TEST new", original_version="20170200")], [ACT_B]),
            version(
                "20170300", [section(text="TEST new", original_version="20170200")], [ACT_B, early]
            ),
        ]
    )
    (disagreement,) = report.disagreements
    assert disagreement.version_number == "20170300"
    assert disagreement.checked_on == date(2017, 3, 1)
    assert disagreement.kind is DisagreementKind.SHOWN_BEFORE_IN_FORCE


def test_a_version_showing_a_wording_without_a_period_disagrees() -> None:
    # 1412/1997 fin § 11: an expired temporary wording merged with a later act's part.
    period = (date(2016, 7, 1), date(2016, 12, 31))
    late = section(text="TEST temporary", parts=["20170200"], temporary=period)
    report = check_consistency(
        [version("20160100", [section(), late], [act("20160100", *period), ACT_B])]
    )
    (disagreement,) = report.disagreements
    assert disagreement.kind is DisagreementKind.SHOWN_SUPERSEDED
    assert disagreement.in_force is not None


def test_a_version_without_a_date_is_listed_as_unchecked() -> None:
    report = check_consistency([version("20160100", [section()], [act("20160100", None)])])
    assert report.unchecked_versions == ("20160100",)


# --- Table-driven cases on the recorded fixtures ------------------------------------------------


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Expected(_Strict):
    not_covered: bool = False
    original_version: str | None = None
    latest_act: str | None = None
    valid_from: date | None = None
    valid_to: date | None = None
    temporary: bool = False
    repealed: bool = False
    validity_uncertain: bool = False
    text_contains: str | None = None


class Case(_Strict):
    name: str
    statute: str
    language: Language
    section: str
    date: date
    covers: tuple[str, ...]
    expect: Expected
    derivation: str


def load_cases() -> list[Case]:
    cases: list[Case] = []
    for path in sorted(CASES_DIR.glob("*.yaml")):
        cases.extend(Case.model_validate(raw) for raw in yaml.safe_load(path.read_text()))
    return cases


CASES = load_cases()
# The phase criterion's list, and the rules this task adds.
REQUIRED_COVERAGE = {
    "pending",
    "unchanged",
    "amended_more_than_once",
    "repealed",
    "swedish",
    "not_covered",
    "part_amended",
    "staggered",
    "pending_note",
    "temporary",
    "replaced_before_in_force",
    "correction",
    "uncertain",
}


def test_the_cases_cover_the_phase_criterion() -> None:
    assert len(CASES) >= MINIMUM_CASES
    assert {tag for case in CASES for tag in case.covers} >= REQUIRED_COVERAGE
    assert len({case.name for case in CASES}) == len(CASES)
    assert any(
        c.statute == "938/2014" and c.section == "38" and c.date == date(2026, 12, 31)
        for c in CASES
    )
    assert any(
        c.statute == "938/2014" and c.section == "38" and c.date == date(2027, 1, 1) for c in CASES
    )


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_case(case: Case) -> None:
    history = recorded_history(case.statute, case.language)
    found = history.in_force(case.section, case.date)
    expect = case.expect
    if expect.not_covered:
        assert found is NOT_COVERED
        return
    assert isinstance(found, HistoricalWording)
    assert found.id.original_version == expect.original_version
    if expect.latest_act is not None:
        assert max(found.part_versions) == expect.latest_act
    assert found.valid_from == expect.valid_from
    if "valid_to" in expect.model_fields_set:
        assert found.valid_to == expect.valid_to
    assert found.temporary == expect.temporary
    assert found.repealed == expect.repealed
    assert found.validity_uncertain == expect.validity_uncertain
    if expect.text_contains is not None:
        assert expect.text_contains in "\n".join(found.subsections)


# --- Every fixture ------------------------------------------------------------------------------


def assert_invariants(history: StatuteHistory, shown: Sequence[ParsedStatute]) -> None:
    """Periods of one key never overlap, separately for permanent and temporary wordings;
    superseded wordings point at a served one with the same period; every wording a version
    shows is in the history or listed as unplaced."""
    by_id = {w.id: w for w in history.wordings}
    for key in {w.id.key for w in history.wordings}:
        served = [w for w in history.of(key) if w.superseded_by is None]
        for temporary in (False, True):
            periods = sorted(
                (w.valid_from, w.valid_to or date.max) for w in served if w.temporary is temporary
            )
            assert all(a[1] <= b[0] for a, b in pairwise(periods)), key
    for wording in history.wordings:
        if wording.superseded_by is not None:
            winner = by_id[wording.superseded_by]
            assert winner.superseded_by is None
            assert (winner.valid_from, winner.valid_to) == (wording.valid_from, wording.valid_to)
    known = set(by_id) | {u.id for u in history.unplaced}
    for parsed in shown:
        for parsed_section in parsed.sections:
            assert (
                parsed_section.key,
                parsed_section.original_version,
                content_hash(parsed_section),
            ) in {(i.key, i.original_version, i.content_hash) for i in known}


@pytest.mark.parametrize(("statute_id", "language"), ACTS, ids=[f"{s} {lang}" for s, lang in ACTS])
def test_every_fixture_builds_a_consistent_history(statute_id: str, language: Language) -> None:
    assert_invariants(recorded_history(statute_id, language), recorded(statute_id, language))


# Per act and language: keys checked and every disagreement ("kind version key"). Listed in the
# task's Notes and under "Needs owner review" in STATUS.md; a new or changed one fails here.
CONSISTENCY: dict[tuple[str, str], tuple[int, list[str]]] = {
    ("13/2003", "fin"): (127, ["shown_before_in_force 20190908 23"]),
    ("13/2003", "swe"): (127, ["shown_before_in_force 20190908 23"]),
    ("1412/1997", "fin"): (
        1563,
        [
            "different_wording 20241106 27b",
            "different_wording 20241106 9",
            "different_wording 20250529 27b",
            "different_wording 20250529 9",
            "different_wording 20250774 27b",
            "different_wording 20250774 9",
            "shown_before_in_force 20241106 7b",
        ],
    ),
    ("1412/1997", "swe"): (
        1563,
        [
            "different_wording 20231242 9",
            "different_wording 20240847 9",
            "different_wording 20241106 27b",
            "different_wording 20241106 9",
            "different_wording 20250529 27b",
            "different_wording 20250529 9",
            "different_wording 20250774 27b",
            "different_wording 20250774 9",
            "different_wording 20260026 27b",
            "shown_before_in_force 20190563 11",
            "shown_before_in_force 20241106 7b",
        ],
    ),
    ("150/1930", "fin"): (7, []),
    ("150/1930", "swe"): (7, []),
    ("434/2003", "fin"): (773, []),
    ("434/2003", "swe"): (773, []),
    ("48/2026", "fin"): (220, []),
    ("48/2026", "swe"): (220, []),
    ("731/2001", "fin"): (413, ["shown_before_in_force 20210425 22"]),
    ("731/2001", "swe"): (413, ["shown_before_in_force 20210425 22"]),
    ("938/2014", "fin"): (
        1137,
        [
            "shown_before_in_force 20170012 10",
            "shown_before_in_force 20170012 51",
            "shown_before_in_force 20190029 15",
            "shown_before_in_force 20240910 20",
            "shown_before_in_force 20240910 27",
            "shown_before_in_force 20240910 28",
            "shown_before_in_force 20240910 4",
            "shown_before_in_force 20240910 8",
            "shown_before_in_force 20240910 8a",
            "shown_before_in_force 20240910 9",
        ],
    ),
    ("938/2014", "swe"): (
        1137,
        [
            "shown_before_in_force 20170012 10",
            "shown_before_in_force 20170012 51",
            "shown_before_in_force 20190029 15",
            "shown_before_in_force 20240910 20",
            "shown_before_in_force 20240910 27",
            "shown_before_in_force 20240910 28",
            "shown_before_in_force 20240910 4",
            "shown_before_in_force 20240910 8",
            "shown_before_in_force 20240910 8a",
            "shown_before_in_force 20240910 9",
        ],
    ),
}

# Flagged (`validity_uncertain`: "key original_version") and unplaced ("reason key") wordings.
FLAGGED: dict[tuple[str, str], tuple[list[str], list[str]]] = {
    ("1412/1997", "fin"): (
        [
            "1 original",
            # Rule A: 984/2022 (to 31.12.2022) left on the permanent wording, 3 superseded copies.
            "11 original",
            "11 original",
            "11 original",
            "11 original",
            "14f original",
            "14g original",
            "14h original",
            "27b 20221023",
            "5a original",
            "5b original",
            "5c original",
            "5d original",
            # Rule A: 1228/2022 (2023 only) left on the permanent wording.
            "9 original",
        ],
        ["empty_period 11"],
    ),
    # § 9: the unread note, and rule A as in Finnish. § 11: rule A, one superseded copy.
    ("1412/1997", "swe"): (["11 original", "11 original", "9 original"], []),
    ("150/1930", "fin"): (
        ["1 original", "2 original", "3 original", "4 original", "5 19380211", "7 original"],
        [],
    ),
    ("150/1930", "swe"): (
        ["1 original", "2 original", "3 original", "4 original", "5 19380211", "7 original"],
        [],
    ),
    ("434/2003", "fin"): (["4 original"], []),
}


@pytest.mark.parametrize(("statute_id", "language"), ACTS, ids=[f"{s} {lang}" for s, lang in ACTS])
def test_the_consistency_check_over_every_fixture(statute_id: str, language: Language) -> None:
    report = check_consistency(recorded(statute_id, language))
    found = sorted(f"{d.kind} {d.version_number} {d.key}" for d in report.disagreements)
    assert report.unchecked_versions == ()
    assert (report.checked, found) == CONSISTENCY[(statute_id, language)]


@pytest.mark.parametrize(("statute_id", "language"), ACTS, ids=[f"{s} {lang}" for s, lang in ACTS])
def test_flagged_and_unplaced_wordings_over_every_fixture(
    statute_id: str, language: Language
) -> None:
    history = recorded_history(statute_id, language)
    flagged = sorted(f"{w.id.key} {w.id.original_version}" for w in history.flagged())
    unplaced = sorted(f"{u.reason} {u.id.key}" for u in history.unplaced)
    assert (flagged, unplaced) == FLAGGED.get((statute_id, language), ([], []))


# Rule B over the fixtures: "key first day: Finnish original_version / Swedish original_version".
LANGUAGE_DIFFERENCES: dict[str, list[str]] = {
    "1412/1997": [
        "14 2008-01-01: original / original",
        "14g 2019-05-01: 20150815 / 20150815",
        "27b 2025-01-01: 20221023 / 20221023",
        "7a 2006-09-01: 20051218 / 20051218",
        "7a 2025-01-01: 20231242 / 20231242",
    ],
    "434/2003": [
        "29 2010-08-01: original / 20100581",
        "53 2010-08-01: original / 20100581",
        "54 2010-08-01: original / 20100581",
    ],
    "731/2001": ["5 2008-01-01: original / original"],
}


@pytest.mark.parametrize("statute_id", sorted(MANIFEST["statutes"]))
def test_finnish_and_swedish_wordings_of_different_acts_over_every_fixture(
    statute_id: str,
) -> None:
    fin = recorded_history(statute_id, Language.FIN)
    swe = recorded_history(statute_id, Language.SWE)
    checked = flag_across_languages(fin, swe)
    found = sorted(
        f"{d.key} {d.day}: {d.fin.original_version} / {d.swe.original_version}"
        for d in checked.differences
    )
    assert found == LANGUAGE_DIFFERENCES.get(statute_id, [])
    # Each difference flags both wordings; no other wording changes.
    for history, flagged in ((fin, checked.fin), (swe, checked.swe)):
        newly = {w.id for w in flagged.flagged()} - {w.id for w in history.flagged()}
        named = {getattr(d, flagged.language.value) for d in checked.differences}
        assert newly <= named
        assert [w.id for w in flagged.wordings] == [w.id for w in history.wordings]


# --- Hypothesis --------------------------------------------------------------------------------


@settings(max_examples=200, deadline=None)
@given(
    act_index=st.integers(min_value=0, max_value=len(ACTS) - 1),
    day=st.dates(min_value=date(1995, 1, 1), max_value=date(2030, 12, 31)),
    data=st.data(),
)
def test_at_most_one_wording_is_served_on_any_day(
    act_index: int, day: date, data: st.DataObject
) -> None:
    history = recorded_history(*ACTS[act_index])
    key = data.draw(st.sampled_from(sorted({w.id.key for w in history.wordings})))
    covering = [w for w in history.of(key) if w.in_force_on(day)]
    assert sum(not w.temporary for w in covering) <= 1
    assert sum(w.temporary for w in covering) <= 1
    found = history.in_force(key, day)
    if covering:
        assert found in covering
        assert isinstance(found, HistoricalWording)
        assert found.temporary == any(w.temporary for w in covering)
    else:
        assert found is NOT_COVERED


KEYS = ("1", "2", "3")


@st.composite
def generated_versions(draw: st.DrawFn) -> list[ParsedStatute]:
    """A random statute: acts with random entry-into-force dates (not in publication order),
    each changing random sections whole or in part, some temporarily, some from a note's date,
    some text corrected."""
    count = draw(st.integers(min_value=1, max_value=6))
    days = st.dates(min_value=date(2015, 1, 2), max_value=date(2022, 12, 31))
    numbers = [f"{2015 + i}{i + 1:04d}" for i in range(count)]
    amendments: list[Amendment] = []
    current = {key: section(key, f"TEST {key}") for key in KEYS}
    versions: list[ParsedStatute] = []
    for number in numbers:
        start = draw(days)
        temporary = draw(st.booleans()) and draw(st.booleans())
        end = start + timedelta(days=draw(st.integers(min_value=0, max_value=400)))
        amendments.append(act(number, start, end if temporary else None))
        shown: list[ParsedSection] = []
        for key in KEYS:
            change = draw(st.sampled_from(["none", "whole", "part", "correct", "repeal"]))
            old = current[key]
            if change == "whole":
                new = section(key, f"TEST {key} {number}", original_version=number)
            elif change == "part":
                new = old.evolve(
                    subsections=(f"TEST {key} part {number}",),
                    part_versions=old.part_versions | {number},
                )
            elif change == "correct":
                new = old.evolve(subsections=(f"{old.subsections[0]} corrected",))
            elif change == "repeal":
                new = section(key, f"{key} § on kumottu TEST {number}", number, repealed=True)
            else:
                new = old
            if temporary and change in {"whole", "part"}:
                shown += [old, new.evolve(temporary_from=start, temporary_to=end)]
            elif change in {"whole", "part"} and draw(st.booleans()):
                # Dated by a note in this version ("tulee voimaan …"), shown plainly later.
                current[key] = new
                shown += [old, new.evolve(pending_from=draw(days))]
            else:
                current[key] = new
                shown.append(new)
        versions.append(version(number, shown, amendments))
    return versions


@settings(max_examples=300, deadline=None)
@given(versions=generated_versions(), seed=st.integers(), days=st.lists(st.dates(), max_size=10))
def test_generated_histories_keep_their_invariants(
    versions: list[ParsedStatute], seed: int, days: list[date]
) -> None:
    history = build_history(versions)
    assert_invariants(history, versions)
    shuffled = list(versions)
    random.Random(seed).shuffle(shuffled)
    assert build_history(shuffled) == history
    for key in KEYS:
        for day in days:
            found = history.in_force(key, day)
            assert found is NOT_COVERED or (
                isinstance(found, HistoricalWording) and found.in_force_on(day)
            )
    report = check_consistency(versions)
    assert report.checked == sum(len({s.key for s in v.sections}) for v in versions)
