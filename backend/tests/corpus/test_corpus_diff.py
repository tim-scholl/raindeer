"""The word-level diff of two wordings of a section (task 13.2, D8): runs of equal, inserted and
deleted text per heading and subsection. Short TEST wordings, and the recorded 1412/1997 § 9
before and after 1.2.2026 (26/2026), read from the fixtures."""

import gzip

from raindeer.corpus.akn import parse_statute
from raindeer.corpus.diff import DiffKind, DiffRun, SubsectionChange, diff_wordings
from raindeer.domain.corpus import Language
from raindeer.evals.corpus_fixtures import fixture_path

EQUAL, INSERT, DELETE = DiffKind.EQUAL, DiffKind.INSERT, DiffKind.DELETE


def run(kind: DiffKind, text: str) -> DiffRun:
    return DiffRun(kind=kind, text=text)


def test_an_unchanged_section_is_all_equal() -> None:
    result = diff_wordings(
        "TEST otsikko",
        ("TEST yksi kaksi.", "TEST kolme."),
        "TEST otsikko",
        ("TEST yksi kaksi.", "TEST kolme."),
    )

    assert not result.changed
    assert result.heading == [run(EQUAL, "TEST otsikko")]
    assert [(s.number, s.change) for s in result.subsections] == [
        (1, SubsectionChange.UNCHANGED),
        (2, SubsectionChange.UNCHANGED),
    ]
    assert result.subsections[0].runs == [run(EQUAL, "TEST yksi kaksi.")]


def test_a_changed_word_shows_as_a_delete_then_an_insert_between_equal_runs() -> None:
    result = diff_wordings(
        None, ("TEST summa on 10 euroa kuussa.",), None, ("TEST summa on 12 euroa kuussa.",)
    )

    assert result.changed
    (subsection,) = result.subsections
    assert subsection.change is SubsectionChange.CHANGED
    assert subsection.runs == [
        run(EQUAL, "TEST summa on "),
        run(DELETE, "10 "),
        run(INSERT, "12 "),
        run(EQUAL, "euroa kuussa."),
    ]


def test_the_runs_rebuild_both_wordings() -> None:
    old = "TEST a b  c\nd e"
    new = "TEST a x c\nd e f"
    (subsection,) = diff_wordings(None, (old,), None, (new,)).subsections

    assert "".join(r.text for r in subsection.runs if r.kind is not INSERT) == old
    assert "".join(r.text for r in subsection.runs if r.kind is not DELETE) == new


def test_text_appended_to_the_end_of_a_subsection_is_the_only_insert() -> None:
    # The last word has no space after it in the older wording; it still matches.
    (subsection,) = diff_wordings(None, ("TEST a b",), None, ("TEST a b c",)).subsections

    assert subsection.change is SubsectionChange.CHANGED
    assert subsection.runs == [run(EQUAL, "TEST a b"), run(INSERT, " c")]
    assert "".join(r.text for r in subsection.runs if r.kind is not DELETE) == "TEST a b c"
    assert "".join(r.text for r in subsection.runs if r.kind is not INSERT) == "TEST a b"


def test_an_added_subsection_is_all_insert() -> None:
    result = diff_wordings(None, ("TEST yksi.",), None, ("TEST yksi.", "TEST kaksi."))

    assert result.changed
    assert [(s.number, s.change) for s in result.subsections] == [
        (1, SubsectionChange.UNCHANGED),
        (2, SubsectionChange.ADDED),
    ]
    assert result.subsections[1].runs == [run(INSERT, "TEST kaksi.")]


def test_a_removed_subsection_is_all_delete() -> None:
    result = diff_wordings(None, ("TEST yksi.", "TEST kaksi."), None, ("TEST yksi.",))

    assert result.changed
    assert result.subsections[1].number == 2
    assert result.subsections[1].change is SubsectionChange.REMOVED
    assert result.subsections[1].runs == [run(DELETE, "TEST kaksi.")]


def test_a_changed_heading() -> None:
    result = diff_wordings(
        "TEST vanha otsikko", ("TEST yksi.",), "TEST uusi otsikko", ("TEST yksi.",)
    )

    assert result.changed
    assert result.heading == [
        run(EQUAL, "TEST "),
        run(DELETE, "vanha "),
        run(INSERT, "uusi "),
        run(EQUAL, "otsikko"),
    ]
    assert result.subsections[0].change is SubsectionChange.UNCHANGED


def test_a_heading_that_appears_or_goes() -> None:
    appears = diff_wordings(None, ("TEST yksi.",), "TEST otsikko", ("TEST yksi.",))
    goes = diff_wordings("TEST otsikko", ("TEST yksi.",), None, ("TEST yksi.",))

    assert appears.heading == [run(INSERT, "TEST otsikko")]
    assert goes.heading == [run(DELETE, "TEST otsikko")]
    assert appears.changed and goes.changed


def test_no_heading_either_side_has_no_runs() -> None:
    assert diff_wordings(None, ("TEST yksi.",), None, ("TEST yksi.",)).heading == []


def test_a_repealed_wording_without_subsections_removes_them_all() -> None:
    result = diff_wordings("TEST otsikko", ("TEST yksi.", "TEST kaksi."), "TEST otsikko", ())

    assert [s.change for s in result.subsections] == [SubsectionChange.REMOVED] * 2


def test_the_diff_does_not_mutate_or_depend_on_the_tuple_kind() -> None:
    old = ["TEST yksi."]
    assert diff_wordings(None, old, None, ["TEST yksi."]).changed is False
    assert old == ["TEST yksi."]


# --- 1412/1997 fin § 9 across 26/2026 (in force 1.2.2026) --------------------------------------


def fixture_subsections(version: str) -> tuple[str | None, tuple[str, ...]]:
    statute = parse_statute(
        gzip.decompress(fixture_path("1412/1997", Language.FIN, version).read_bytes())
    )
    (section,) = statute.wordings("9")
    return section.heading, section.subsections


def test_section_9_before_and_after_26_2026() -> None:
    # 20250774 is the last consolidated version before 26/2026, 20260026 the first with it.
    old_heading, old = fixture_subsections("20250774")
    new_heading, new = fixture_subsections("20260026")

    result = diff_wordings(old_heading, old, new_heading, new)

    assert result.changed
    assert result.heading == [run(EQUAL, "Perusosan suuruus")]
    assert [s.change for s in result.subsections] == [
        SubsectionChange.CHANGED,
        SubsectionChange.CHANGED,
        SubsectionChange.UNCHANGED,
        SubsectionChange.UNCHANGED,
    ]
    first, second = result.subsections[0].runs, result.subsections[1].runs
    # The changed words are the amount and the four shares of the basic amount, as the
    # consolidated versions show them.
    assert [(r.kind, r.text) for r in first if r.kind is not EQUAL] == [
        (DELETE, "463,77 "),
        (INSERT, "449,86 "),
        (DELETE, "85 "),
        (INSERT, "86 "),
        (DELETE, "70 "),
        (INSERT, "72,2 "),
        (DELETE, "63 "),
        (INSERT, "65 "),
    ]
    assert [(r.kind, r.text) for r in second if r.kind is not EQUAL] == [
        (DELETE, "14 "),
        (INSERT, "15 "),
    ]
    # The rest of the wording is shown as it is, and the runs rebuild both texts.
    assert "".join(r.text for r in first if r.kind is not INSERT) == old[0]
    assert "".join(r.text for r in first if r.kind is not DELETE) == new[0]
    assert any(r.kind is EQUAL and "Toimeentulotuen perusosa" in r.text for r in first)
