"""The Akoma Ntoso parser on the recorded Finlex fixtures (task 5.3, ADR-0020).

Expected values are read from the fixtures' XML; the hand-written extracts at the end are TEST
documents for what no recorded act shows (an act that restarts numbering per chapter, an unknown
element, a DOCTYPE).
"""

import gzip
from collections import Counter
from datetime import date

import pytest

from raindeer.corpus.akn import AknParseError, ParsedSection, ParsedStatute, parse_statute
from raindeer.domain.corpus import Language
from raindeer.evals.corpus_fixtures import fixture_path, read_manifest

MANIFEST = read_manifest()
VERSIONS = [
    (statute_id, Language(language), entry["version"])
    for statute_id, languages in MANIFEST["statutes"].items()
    for language, recorded in languages.items()
    for entry in recorded["versions"]
]


def parse_fixture(statute_id: str, language: str, version: str) -> ParsedStatute:
    return parse_statute(
        gzip.decompress(fixture_path(statute_id, Language(language), version).read_bytes())
    )


def only(statute: ParsedStatute, key: str) -> ParsedSection:
    (section,) = statute.wordings(key)
    return section


# --- 938/2014 fin@20260632: the task's reference version ---------------------------------------


@pytest.fixture(scope="module")
def housing() -> ParsedStatute:
    return parse_fixture("938/2014", "fin", "20260632")


def test_statute_metadata(housing: ParsedStatute) -> None:
    assert housing.statute_id == "938/2014"
    assert housing.title == "Laki yleisestä asumistuesta"
    assert housing.language is Language.FIN
    assert housing.version_number == "20260632"
    assert housing.date_consolidated == date(2026, 6, 26)
    assert housing.entry_into_force == date(2015, 1, 1)
    assert housing.entry_into_force_note == "13 § 1.9.2015"
    assert not housing.numbered_by_chapter


def test_amended_by_lists_each_act_with_its_entry_into_force(housing: ParsedStatute) -> None:
    amendments = {amendment.statute_id: amendment for amendment in housing.amended_by}

    assert amendments["53/2026"].version_number == "20260053"
    assert amendments["53/2026"].entry_into_force == date(2026, 5, 1)
    assert amendments["632/2026"].version_number == "20260632"
    assert amendments["632/2026"].entry_into_force == date(2027, 1, 1)
    assert amendments["1151/2022"].note == "muutt. 25 §:ää sekä väliaikaisesti 51 §:ää"


def test_section_38_is_parsed_twice_pending_and_current(housing: ParsedStatute) -> None:
    current, pending = housing.wordings("38")

    assert pending.original_version == "20260632"
    assert pending.pending_from == date(2027, 1, 1)
    assert pending.eid == "chp_6__sec_38v20260632"
    assert pending.subsections == (
        "Asiavirheen korjaamisesta säädetään hallintolain (434/2003) 50 §:ssä.",
    )
    assert current.original_version == "original"
    assert current.pending_from is None
    assert current.eid == "chp_6__sec_38"
    assert len(current.subsections) == 2
    assert current.subsections[0].startswith("Jos Kansaneläkelaitoksen päätös perustuu")
    for wording in (current, pending):
        assert wording.label == "38 §"
        assert wording.heading == "Asiavirheen korjaaminen"
        assert wording.chapter_label == "6 luku"


def test_the_pending_wording_keeps_its_cross_act_reference(housing: ParsedStatute) -> None:
    _, pending = housing.wordings("38")

    (ref,) = pending.refs
    assert ref.statute_id == "434/2003"
    assert ref.section == "50"
    assert ref.chapter is None
    assert ref.text == "(434/2003) 50 §:ssä"


def test_original_versions_of_amended_and_unchanged_sections(housing: ParsedStatute) -> None:
    assert only(housing, "4").original_version == "20240836"
    assert only(housing, "3").original_version == "original"
    assert only(housing, "3").pending_from is None


def test_sections_come_in_document_order(housing: ParsedStatute) -> None:
    keys = list(dict.fromkeys(section.key for section in housing.sections))

    assert keys[:4] == ["1", "2", "3", "4"]
    assert keys.index("37") < keys.index("38") < keys.index("39")


def test_swedish_section_38_is_split_the_same_way() -> None:
    statute = parse_fixture("938/2014", "swe", "20260632")

    current, pending = statute.wordings("38")
    assert statute.language is Language.SWE
    assert statute.title == "Lag om allmänt bostadsbidrag"
    assert pending.pending_from == date(2027, 1, 1)
    assert pending.original_version == "20260632"
    assert current.pending_from is None
    assert current.original_version == "original"


# --- Repealed sections ----------------------------------------------------------------------------


def test_headings_leave_out_finlex_amendment_labels() -> None:
    statute = parse_fixture("1412/1997", "fin", "20260895")

    # The XML has `… rakenne <ref href="#entryIntoForce_20221023">(9.12.2022/1023)</ref>`.
    assert statute.wordings("9")[0].chapter_heading == "Toimeentulotuen määräytyminen ja rakenne"


def test_a_repealed_section_is_marked() -> None:
    statute = parse_fixture("1412/1997", "fin", "20260895")

    section = only(statute, "5c")
    assert section.repealed
    assert section.pending_from is None
    assert section.heading is None
    assert section.subsections == ("5 c § on kumottu L:lla 26.6.2015/815.",)


def test_a_pending_repeal_comes_before_the_wording_in_force() -> None:
    statute = parse_fixture("1412/1997", "fin", "20151517")

    current, repeal = statute.wordings("5c")
    assert repeal.repealed
    assert repeal.pending_from == date(2017, 1, 1)
    assert repeal.original_version == "20150815"
    assert not current.repealed
    assert current.pending_from is None
    assert current.original_version == "20091555"
    assert current.heading == "Valtionosuuden vahvistaminen"


def test_a_swedish_pending_repeal_inside_a_subsection_is_read() -> None:
    statute = parse_fixture("1412/1997", "swe", "20151517")

    current, repeal = statute.wordings("5c")
    assert repeal.repealed
    assert repeal.pending_from == date(2017, 1, 1)
    assert not current.repealed


# --- Pending and temporary parts inside a section -------------------------------------------------


def test_a_pending_subsection_gives_a_second_wording() -> None:
    statute = parse_fixture("1412/1997", "fin", "20151517")

    current, pending = statute.wordings("7c")
    assert pending.pending_from == date(2017, 1, 1)
    assert current.pending_from is None
    # Both are 7 c § as worded by 1218/2005; the subsection inside differs.
    assert current.original_version == pending.original_version == "20051218"
    assert "20150815" in pending.part_versions
    assert "20150815" not in current.part_versions
    assert "1) lasten päivähoitomenot;" in current.subsections[0]
    assert "lasten päivähoitomenot" not in pending.subsections[0]
    assert pending.subsections[0].startswith(
        "Täydentävää toimeentulotukea myönnettäessä otetaan huomioon"
    )
    assert pending.subsections[0].split("\n")[1] == (
        "1) muut kuin 7 b §:ssä tarkoitetut asumisesta aiheutuvat menot; sekä"
    )
    assert current.subsections[1:] == pending.subsections[1:]


def test_a_pending_paragraph_gives_a_second_wording() -> None:
    statute = parse_fixture("1412/1997", "fin", "20161084")

    current, pending = statute.wordings("9")
    assert pending.pending_from == date(2017, 1, 1)
    assert current.subsections[0] != pending.subsections[0]
    assert current.subsections[1:] == pending.subsections[1:]


@pytest.mark.parametrize(
    ("language", "marker"),
    [
        ("fin", "3 momentti on kumottu L:lla 9.12.2022/1023."),
        ("swe", "3 mom. har upphävts genom L 9.12.2022/1023."),
    ],
)
def test_a_pending_subsection_repeal_gives_a_second_wording(language: str, marker: str) -> None:
    # "3 momentti on kumottu L:lla 9.12.2022/1023, joka tulee voimaan 1.1.2023. Aiempi
    # sanamuoto kuuluu:" is the subsection's own text, followed by the earlier subsection.
    statute = parse_fixture("1412/1997", language, "20221023")

    current, pending = statute.wordings("1")
    assert current.pending_from is None
    assert pending.pending_from == date(2023, 1, 1)
    assert not current.repealed and not pending.repealed
    assert current.subsections[2].startswith(("Matkakorvauksen", "Syftet med"))
    # The marker as later versions show it, without the note's clause.
    assert pending.subsections[2] == marker
    assert current.subsections[:2] == pending.subsections[:2]
    assert not current.validity_unread and not pending.validity_unread


def test_the_pending_subsection_repeal_in_section_24_is_read_too() -> None:
    statute = parse_fixture("1412/1997", "fin", "20221023")

    current, pending = statute.wordings("24")
    assert pending.pending_from == date(2023, 1, 1)
    assert pending.subsections[2] == "3 momentti on kumottu L:lla 9.12.2022/1023."
    assert not any("Aiempi sanamuoto" in text for text in current.subsections)


def test_a_pending_heading_keeps_the_earlier_heading_from_the_note() -> None:
    statute = parse_fixture("1412/1997", "fin", "20151517")

    current, pending = statute.wordings("26")
    assert current.heading == "Ulosmittaus- ja siirtokielto"
    assert pending.heading not in (None, "Ulosmittaus- ja siirtokielto")
    assert pending.pending_from == date(2017, 1, 1)


def test_an_added_subsection_is_left_out_until_it_takes_effect() -> None:
    statute = parse_fixture("1412/1997", "fin", "20150815")

    current, pending = statute.wordings("18")
    assert pending.pending_from == date(2017, 1, 1)
    assert len(pending.subsections) == len(current.subsections) + 1


def test_temporary_subsections_give_a_temporary_wording() -> None:
    statute = parse_fixture("1412/1997", "fin", "20221228")

    permanent, temporary = statute.wordings("9")
    assert temporary.temporary_from == date(2023, 1, 1)
    assert temporary.temporary_to == date(2023, 12, 31)
    assert temporary.pending_from is None
    assert permanent.temporary_from is None
    # The permanent wording shows subsection 4 as repealed and has no subsection 5.
    assert len(permanent.subsections) == 4
    assert permanent.subsections[3] == "4 momentti on kumottu L:lla 29.12.2005/1218."
    assert len(temporary.subsections) == 5
    assert temporary.subsections[3].startswith("Poiketen siitä, mitä 1 momentin 4 ja 5")


def test_a_section_with_a_pending_and_a_temporary_change_gives_three_wordings() -> None:
    statute = parse_fixture("1412/1997", "fin", "20221023")

    base, pending, temporary = statute.wordings("11")
    assert (base.pending_from, base.temporary_from) == (None, None)
    assert pending.pending_from == date(2023, 1, 1)
    assert pending.temporary_from is None
    assert (temporary.temporary_from, temporary.temporary_to) == (
        date(2022, 12, 9),
        date(2022, 12, 31),
    )
    # The temporary period starts before the pending date, so it builds on the base wording.
    assert temporary.subsections[2] == base.subsections[2]
    assert pending.subsections[2] != base.subsections[2]


# --- References ---------------------------------------------------------------------------------


def test_references_to_other_acts_carry_their_section_and_chapter() -> None:
    refs = {
        (ref.statute_id, ref.chapter, ref.section)
        for section in parse_fixture("1412/1997", "fin", "20260895").sections
        for ref in section.refs
    }

    assert ("1301/2014", None, "52") in refs
    assert all(statute_id != "" for statute_id, _, _ in refs)


def test_government_proposals_are_not_act_references(housing: ParsedStatute) -> None:
    for section in housing.sections:
        for ref in section.refs:
            assert "government-proposal" not in ref.href


# --- Every fixture ------------------------------------------------------------------------------


# Parts the parser reports instead of reading (5.4 follow-up): an expired temporary subsection
# followed by its earlier form, Swedish only; the Finnish text gives no earlier form.
GALLDE_TEMPORART = (
    "4 mom. gällde temporärt 1.1.2023\u201331.12.2023 genom L 1228/2022. Den tidigare formen lyder:"
)
UNREAD = {
    ("1412/1997", "swe", "20231242"): ("9", (GALLDE_TEMPORART,)),
    ("1412/1997", "swe", "20240847"): ("9", (GALLDE_TEMPORART,)),
}


@pytest.mark.parametrize(
    ("statute_id", "language", "version"),
    VERSIONS,
    ids=[f"{s}-{lang}@{v}" for s, lang, v in VERSIONS],
)
def test_every_fixture_parses(statute_id: str, language: Language, version: str) -> None:
    statute = parse_fixture(statute_id, language, version)

    assert statute.statute_id == statute_id
    assert statute.language is language
    assert statute.sections
    assert statute.unknown_in_sections == {}
    unread_key, unread_notes = UNREAD.get((statute_id, language, version), (None, ()))
    assert statute.unread_notes == unread_notes
    assert {s.key for s in statute.sections if s.validity_unread} == (
        {unread_key} if unread_key else set()
    )
    # At most one wording of a key without a pending date or a temporary period: the current one.
    current = Counter(
        section.key
        for section in statute.sections
        if section.pending_from is None and section.temporary_from is None
    )
    assert [key for key, count in current.items() if count > 1] == []


PAIRS = sorted({(statute_id, version) for statute_id, _, version in VERSIONS})

# Where one language's document gives a dated wording and its note and the other doesn't (read in
# the XML, task 5.3 Notes): (statute, version) -> keys.
LANGUAGES_DIFFER = {
    ("1412/1997", "20190563"): {"11"},  # Finnish only: 1172/2018 points 7 and 8 from 1.8.2019
    ("1412/1997", "20221228"): {"11"},  # Finnish only: 984/2022's temporary points 8 and 9
    ("1412/1997", "20230411"): {"11"},  # the same, one version later
    ("938/2014", "20170012"): {"5", "13"},  # Swedish only: 12/2017 from 1.3.2017; 13 § 1.9.2015
    ("938/2014", "20170479"): {"5", "13"},
    ("938/2014", "20170480"): {"13"},
}


def conditions(statute: ParsedStatute, key: str) -> list[tuple[object, ...]]:
    return [
        (w.pending_from, w.temporary_from, w.temporary_to, w.repealed)
        for w in statute.wordings(key)
    ]


@pytest.mark.parametrize(("statute_id", "version"), PAIRS, ids=[f"{s}@{v}" for s, v in PAIRS])
def test_finnish_and_swedish_have_the_same_section_keys(statute_id: str, version: str) -> None:
    finnish = parse_fixture(statute_id, "fin", version)
    swedish = parse_fixture(statute_id, "swe", version)

    keys = list(dict.fromkeys(s.key for s in finnish.sections))

    assert keys == list(dict.fromkeys(s.key for s in swedish.sections))
    differ = {key for key in keys if conditions(finnish, key) != conditions(swedish, key)}
    assert differ == LANGUAGES_DIFFER.get((statute_id, version), set())


# --- Hand-written TEST extracts -------------------------------------------------------------------

AKN = "http://docs.oasis-open.org/legaldocml/ns/akn/3.0"
FINLEX = "http://data.finlex.fi/schema/finlex"


def extract(body: str, *, prolog: str = "") -> bytes:
    """A minimal consolidated statute (TEST) around `body`, the provisions wrapper's content."""
    return f"""{prolog}<akomaNtoso xmlns="{AKN}" xmlns:finlex="{FINLEX}">
<act name="main"><meta><identification source="#f">
<FRBRWork><FRBRuri value="/akn/fi/act/statute-consolidated/2099/1"/></FRBRWork>
<FRBRExpression><FRBRdate date="2099-02-01" name="dateConsolidated"/>
<FRBRversionNumber value="20990002"/><FRBRlanguage language="fin"/></FRBRExpression>
</identification><proprietary source="#f">
<finlex:inForce><finlex:dateEntryIntoForce date="2099-01-01"/></finlex:inForce>
<finlex:amendedBy/></proprietary></meta>
<preface><p><docNumber>1/2099</docNumber><docTitle>TEST laki</docTitle></p></preface>
<body><hcontainer name="statuteProvisionsWrapper">{body}</hcontainer></body></act>
</akomaNtoso>""".encode()


def section(eid: str, label: str, text: str) -> str:
    return (
        f'<section eId="{eid}"><num>{label}</num>'
        f'<subsection eId="{eid}__subsec_1"><content><p>{text}</p></content></subsection>'
        "</section>"
    )


def test_an_act_that_restarts_numbering_per_chapter_keys_by_chapter() -> None:
    statute = parse_statute(
        extract(
            '<chapter eId="chp_1"><num>1 luku</num><heading>Alku</heading>'
            + section("chp_1__sec_1", "1 §", "TEST yksi.")
            + section("chp_1__sec_2", "2 §", "TEST kaksi.")
            + '</chapter><chapter eId="chp_3a"><num>3 a luku</num><heading>Loppu</heading>'
            + section("chp_3a__sec_1", "1 §", "TEST kolme.")
            + section("chp_3a__sec_12a", "12 a §", "TEST neljä.")
            + "</chapter>"
        )
    )

    assert statute.numbered_by_chapter
    assert [s.key for s in statute.sections] == ["1:1", "1:2", "3a:1", "3a:12a"]
    assert statute.sections[2].chapter_label == "3 a luku"
    assert statute.sections[2].chapter_heading == "Loppu"


def test_continuous_numbering_keys_by_section_number_alone() -> None:
    statute = parse_statute(
        extract(
            '<chapter eId="chp_1"><num>1 luku</num>'
            # Finlex mixes a thin space and a plain space before the section sign.
            + section("chp_1__sec_1", "1\u2009§", "TEST yksi.")
            + '</chapter><chapter eId="chp_2"><num>2 luku</num>'
            + section("chp_2__sec_2", "2 §", "TEST kaksi.")
            + "</chapter>"
        )
    )

    assert not statute.numbered_by_chapter
    assert [(s.key, s.label) for s in statute.sections] == [("1", "1 §"), ("2", "2 §")]


def test_an_unknown_element_in_a_section_is_kept_as_text_and_counted() -> None:
    statute = parse_statute(
        extract(
            '<section eId="sec_1"><num>1 §</num>'
            '<subsection eId="sec_1__subsec_1"><content><p>TEST <mystery>outo</mystery> teksti.'
            "</p></content></subsection><wrapUp>TEST loppu.</wrapUp></section>"
        )
    )

    assert only(statute, "1").subsections == ("TEST outo teksti.", "TEST loppu.")
    assert statute.unknown_in_sections == {"mystery": 1, "wrapUp": 1}


def test_a_validity_note_naming_another_section_is_unread() -> None:
    statute = parse_statute(
        extract(
            section("sec_1", "1 §", "TEST uusi.")
            + '<hcontainer name="noteAuthorial"><content><p>L:lla 5/2099 muutettu 2 § tulee'
            " voimaan 1.1.2100. Aiempi sanamuoto kuuluu:</p></content></hcontainer>"
            + section("sec_2", "2 §", "TEST toinen.")
        )
    )

    first = only(statute, "1")
    assert first.pending_from is None
    assert first.validity_unread
    assert statute.unread_notes == (
        "L:lla 5/2099 muutettu 2 § tulee voimaan 1.1.2100. Aiempi sanamuoto kuuluu:",
    )
    assert only(statute, "2").subsections == ("TEST toinen.",)


def test_an_entry_into_force_note_without_a_date_is_unread() -> None:
    statute = parse_statute(
        extract(
            section("sec_1v20990002", "1 §", "TEST uusi.")
            + '<hcontainer name="noteAuthorial"><content><p>L:lla 2/2099 muutettu 1 § tulee'
            " voimaan myöhemmin. Aiempi sanamuoto kuuluu:</p></content></hcontainer>"
            + section("sec_1", "1 §", "TEST vanha.")
        )
    )

    current, unread = statute.wordings("1")
    assert unread.validity_unread
    assert unread.pending_from is None
    assert current.subsections == ("TEST vanha.",)
    assert not current.validity_unread
    assert statute.unread_notes == (
        "L:lla 2/2099 muutettu 1 § tulee voimaan myöhemmin. Aiempi sanamuoto kuuluu:",
    )


def point(eid: str, number: str, text: str, inner: str = "") -> str:
    return (
        f'<paragraph eId="{eid}"><num>{number}</num><content><p>{text}</p></content>'
        f"{inner}</paragraph>"
    )


def subsection(eid: str, text: str) -> str:
    return f'<subsection eId="{eid}"><content><p>{text}</p></content></subsection>'


def test_a_pending_point_repeal_gives_a_second_wording() -> None:
    # Finlex writes a repealed point without a number; its position names it.
    statute = parse_statute(
        extract(
            '<section eId="sec_1"><num>1 §</num><subsection eId="sec_1__subsec_1">'
            + point("sec_1__subsec_1__para_1", "1)", "TEST yksi;")
            + '<paragraph eId="sec_1__subsec_1__para_2v20990005"><content><p><i>2 kohta on'
            " kumottu L:lla 1.12.2099/5, joka tulee voimaan 1.1.2100. Aiempi sanamuoto kuuluu:"
            "</i></p></content></paragraph>"
            + point("sec_1__subsec_1__para_2", "2)", "TEST kaksi;")
            + point("sec_1__subsec_1__para_3", "3)", "TEST kolme.")
            + "</subsection></section>"
        )
    )

    current, pending = statute.wordings("1")
    assert current.subsections == ("1) TEST yksi;\n2) TEST kaksi;\n3) TEST kolme.",)
    assert pending.pending_from == date(2100, 1, 1)
    assert pending.subsections == (
        "1) TEST yksi;\n2 kohta on kumottu L:lla 1.12.2099/5.\n3) TEST kolme.",
    )
    assert statute.unread_notes == ()


def test_a_swedish_pending_subsection_repeal_is_read() -> None:
    statute = parse_statute(
        extract(
            '<section eId="sec_1"><num>1 §</num>'
            + subsection("sec_1__subsec_1", "TEST ett.")
            + subsection(
                "sec_1__subsec_2v20990005",
                "2 mom. har upphävts genom L 1.12.2099/5, som träder i kraft 1.1.2100. Den"
                " tidigare formen lyder:",
            )
            + subsection("sec_1__subsec_2", "TEST två.")
            + "</section>"
        )
    )

    current, pending = statute.wordings("1")
    assert current.subsections == ("TEST ett.", "TEST två.")
    assert pending.subsections == ("TEST ett.", "2 mom. har upphävts genom L 1.12.2099/5.")
    assert pending.pending_from == date(2100, 1, 1)


@pytest.mark.parametrize(
    "marker",
    [
        # No earlier wording follows: what applies until then is unknown.
        "2 momentti on kumottu L:lla 1.12.2099/5, joka tulee voimaan 1.1.2100.",
        # Names another position than its own.
        "3 momentti on kumottu L:lla 1.12.2099/5, joka tulee voimaan 1.1.2100. Aiempi"
        " sanamuoto kuuluu:",
        # No readable date.
        "2 momentti on kumottu L:lla 1.12.2099/5, joka tulee voimaan myöhemmin. Aiempi"
        " sanamuoto kuuluu:",
        # The act named without its date of issue: no act number to date it by.
        "2 momentti on kumottu L:lla 5/2099, joka tulee voimaan 1.1.2100. Aiempi sanamuoto kuuluu:",
        # An earlier wording after a part that isn't a repeal (1412/1997 swe § 9).
        "2 mom. gällde temporärt 1.1.2099\u201331.12.2099 genom L 5/2099. Den tidigare formen"
        " lyder:",
    ],
    ids=["no earlier wording", "wrong position", "no date", "no act", "not a repeal"],
)
def test_a_pending_part_repeal_that_cant_be_paired_is_unread(marker: str) -> None:
    statute = parse_statute(
        extract(
            '<section eId="sec_1"><num>1 §</num>'
            + subsection("sec_1__subsec_1", "TEST yksi.")
            + subsection("sec_1__subsec_2v20990005", marker)
            + subsection("sec_1__subsec_2", "TEST kaksi.")
            + "</section>"
        )
    )

    assert statute.unread_notes == (marker,)
    assert all(wording.validity_unread for wording in statute.wordings("1"))


def test_a_pending_part_repeal_followed_by_a_note_is_unread() -> None:
    marker = (
        "2 momentti on kumottu L:lla 1.12.2099/5, joka tulee voimaan 1.1.2100. Aiempi sanamuoto"
        " kuuluu:"
    )
    statute = parse_statute(
        extract(
            '<section eId="sec_1"><num>1 §</num>'
            + subsection("sec_1__subsec_1", "TEST yksi.")
            + subsection("sec_1__subsec_2v20990005", marker)
            + '<hcontainer name="noteAuthorial"><content><p>TEST huomautus.</p></content>'
            "</hcontainer></section>"
        )
    )

    assert statute.unread_notes == (marker,)


def test_a_past_part_repeal_is_plain_text() -> None:
    statute = parse_statute(
        extract(
            '<section eId="sec_1"><num>1 §</num>'
            + subsection("sec_1__subsec_1", "TEST yksi.")
            + subsection("sec_1__subsec_2v20990005", "2 momentti on kumottu L:lla 1.12.2099/5.")
            + "</section>"
        )
    )

    (wording,) = statute.wordings("1")
    assert wording.subsections == ("TEST yksi.", "2 momentti on kumottu L:lla 1.12.2099/5.")
    assert statute.unread_notes == ()


def test_a_dated_sub_point_inside_a_point_gives_two_wordings() -> None:
    note = (
        '<hcontainer name="noteAuthorial"><content><p>L:lla 2/2099 muutettu a kohta tulee voimaan'
        " 1.1.2100. Aiempi sanamuoto kuuluu:</p></content></hcontainer>"
    )
    statute = parse_statute(
        extract(
            '<section eId="sec_1"><num>1 §</num><subsection eId="sec_1__subsec_1">'
            + point(
                "sec_1__subsec_1__para_1",
                "1)",
                "TEST kohta;",
                point("sec_1__subsec_1__para_1__subpara_av20990002", "a)", "TEST uusi;")
                + note
                + point("sec_1__subsec_1__para_1__subpara_a", "a)", "TEST vanha;"),
            )
            + "</subsection></section>"
        )
    )

    # The note grammar doesn't name sub-points ("a kohta"): both sides stay in the text, and the
    # wording and the note are reported instead of passing as one clean wording.
    (wording,) = statute.wordings("1")
    assert wording.subsections == ("1) TEST kohta;\na) TEST uusi;\na) TEST vanha;",)
    assert statute.unread_notes == (
        "L:lla 2/2099 muutettu a kohta tulee voimaan 1.1.2100. Aiempi sanamuoto kuuluu:",
    )
    assert wording.validity_unread


def test_a_validity_note_after_a_chapter_number_is_reported() -> None:
    statute = parse_statute(
        extract(
            '<chapter eId="chp_1"><num>1 luku</num>'
            '<hcontainer name="noteAuthorial"><content><p>L:lla 2/2099 muutettu 1 § tulee voimaan'
            " 1.1.2100.</p></content></hcontainer>"
            + section("chp_1__sec_1", "1 §", "TEST yksi.")
            + "</chapter>"
        )
    )

    assert statute.unread_notes == ("L:lla 2/2099 muutettu 1 § tulee voimaan 1.1.2100.",)


def test_a_pending_date_inside_a_temporary_period_is_flagged() -> None:
    def note(text: str) -> str:
        return f'<hcontainer name="noteAuthorial"><content><p>{text}</p></content></hcontainer>'

    statute = parse_statute(
        extract(
            '<section eId="sec_1"><num>1 §</num>'
            '<subsection eId="sec_1__subsec_1v20990003"><content><p>TEST väliaikainen.</p>'
            "</content></subsection>"
            + note(
                "L:lla 3/2099 lisätty 1 momentti on väliaikaisesti voimassa 1.1.2100–31.12.2100."  # noqa: RUF001
            )
            + '<subsection eId="sec_1__subsec_2v20990004"><content><p>TEST uusi.</p></content>'
            "</subsection>"
            + note("L:lla 4/2099 lisätty 2 momentti tulee voimaan 1.6.2100.")
            + "</section>"
        )
    )

    # No whole-section wording shows both from 1.6.2100, so every wording is flagged.
    wordings = statute.wordings("1")
    assert len(wordings) == 3
    assert all(w.validity_unread for w in wordings)


def test_a_doctype_is_refused() -> None:
    xml = extract(
        section("sec_1", "1 §", "&x;"),
        prolog='<!DOCTYPE akomaNtoso [<!ENTITY x SYSTEM "file:///etc/passwd">]>',
    )

    with pytest.raises(AknParseError, match="DOCTYPE"):
        parse_statute(xml)


@pytest.mark.parametrize(
    "xml",
    [b"", b"<akomaNtoso", b"<html/>", b'<akomaNtoso xmlns="urn:other"><act/></akomaNtoso>'],
    ids=["empty", "malformed", "not-akn", "wrong-namespace"],
)
def test_input_that_is_not_a_finlex_statute_is_refused(xml: bytes) -> None:
    with pytest.raises(AknParseError):
        parse_statute(xml)
