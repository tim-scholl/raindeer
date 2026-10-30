"""The legal reference parser (`corpus.references`, task 5.8): table tests per pattern in Finnish
and Swedish, decisions' `legal_basis` strings, and references sampled from the recorded fixtures
with their expected targets. The texts in the tables are written for the tests unless a case
says it was sampled."""

import pytest
from test_corpus_history import recorded_history

from raindeer.corpus.akn import ActRef
from raindeer.corpus.ingest_refs import key_order
from raindeer.corpus.references import (
    ACT_NAMES,
    ParsedReferences,
    ResolvedKind,
    Unresolved,
    expand_range,
    parse_references,
)
from raindeer.corpus.statutes import STATUTES
from raindeer.domain.corpus import Language
from raindeer.domain.kinds import DocumentType
from raindeer.evals.documents.golden import load_golden
from raindeer.evals.documents.paths import GOLDEN_DIR

FIN, SWE = Language.FIN, Language.SWE
OWN = "938/2014"

type Target = tuple[str, str | None, int | None]


def anchor(text: str, statute_id: str) -> ActRef:
    return ActRef(
        href=f"https://finlex.fi/TEST/{statute_id}",
        text=text,
        statute_id=statute_id,
        chapter=None,
        section=None,
    )


def parse(
    text: str,
    language: Language = FIN,
    *,
    statute_id: str | None = OWN,
    key: str | None = "20",
    anchors: tuple[ActRef, ...] = (),
    order: tuple[str, ...] = (),
) -> ParsedReferences:
    return parse_references(
        (text,),
        language=language,
        statute_id=statute_id,
        section_key=key,
        anchors=anchors,
        section_order=order,
    )


def targets(parsed: ParsedReferences) -> list[Target]:
    return [(t.statute_id, t.section_key, t.subsection) for t in parsed.targets]


# --- Finnish -------------------------------------------------------------------------------------

FINNISH: list[tuple[str, list[Target]]] = [
    ("tuki myönnetään 7 §:n 2 momentissa tarkoitetulle", [(OWN, "7", 2)]),
    ("siitä säädetään 8 a §:ssä", [(OWN, "8a", None)]),
    ("siitä säädetään tämän lain 12 §:ssä", [(OWN, "12", None)]),
    ("edellä 3 §:ssä tarkoitettu", [(OWN, "3", None)]),
    ("jäljempänä 30 §:ssä säädetään", [(OWN, "30", None)]),
    ("hallintolain (434/2003) 50 §:ssä", [("434/2003", "50", None)]),
    ("6 ja 7 §:ssä säädetään", [(OWN, "6", None), (OWN, "7", None)]),
    ("7, 7 a ja 9 c §:ssä", [(OWN, "7", None), (OWN, "7a", None), (OWN, "9c", None)]),
    ("10\u201312 §:ssä", [(OWN, "10", None), (OWN, "11", None), (OWN, "12", None)]),
    ("36 §:n 1 ja 2 momentissa", [(OWN, "36", 1), (OWN, "36", 2)]),
    ("12 §:n 4 momentin 1 kohdan mukaan", [(OWN, "12", 4)]),
    ("7 ja 8 §:n 1 momentissa", [(OWN, "7", None), (OWN, "8", 1)]),
    (
        "lastensuojelulain (417/2007) 35 §:ssä ja 36 §:n 1 momentissa",
        [("417/2007", "35", None), ("417/2007", "36", 1)],
    ),
    # Acts in the corpus by name: Kela's act and hallintolaki.
    ("Kansaneläkelaitoksesta annetun lain 12 d §:ssä", [("731/2001", "12d", None)]),
    ("hallintolain 34 §:ssä", [("434/2003", "34", None)]),
    ("yleistukilain 5 §:ssä", [("48/2026", "5", None)]),
    # Corpus acts don't restart numbering per chapter, so the chapter is dropped.
    ("hallintolain (434/2003) 7 a luvun 49 a §:ssä", [("434/2003", "49a", None)]),
    # Another act cited with its chapter is keyed by chapter.
    (
        "työttömyysturvalain (1290/2002) 2 luvun 14 §:ssä tai 2 a luvun 13 §:ssä",
        [("1290/2002", "2:14", None), ("1290/2002", "2a:13", None)],
    ),
    # A name seen earlier with its number.
    (
        "työttömyysturvalain (1290/2002) 3 §:ssä; työttömyysturvalain 2 luvun 16 §:n 1 momentissa",
        [("1290/2002", "3", None), ("1290/2002", "2:16", 1)],
    ),
    # Anaphora: the act, the chapter.
    (
        "rikoslain (39/1889) 38 luvun 1 §:n tai viimeksi mainitun lain 40 luvun 5 §:n mukaan",
        [("39/1889", "38:1", None), ("39/1889", "40:5", None)],
    ),
    (
        "työttömyysturvalain (1290/2002) 6 luvun 3 §:ssä ja mainitun luvun 2 §:n 1 momentissa",
        [("1290/2002", "6:3", None), ("1290/2002", "6:2", 1)],
    ),
    # An act alone, an act's chapter alone: a row without a section.
    ("sosiaalihuoltolain (1301/2014) mukaan", [("1301/2014", None, None)]),
    ("siitä säädetään sosiaalihuoltolain (1301/2014) 6 luvussa", [("1301/2014", None, None)]),
    # One row per target in a wording.
    ("7 §:ssä ja 7 §:ssä", [(OWN, "7", None)]),
    ("lain (586/1996) 3 §:ssä ja lain (586/1996) mukaan", [("586/1996", "3", None)]),
    # A bare section later in the sentence continues the other act, and its chapter; "tämän lain"
    # switches back; a new sentence starts with the citing act.
    (
        "lastensuojelulain (417/2007) 35 §:ssä tarkoitettua tukea sekä 76 a §:ssä tarkoitettua"
        " tukea",
        [("417/2007", "35", None), ("417/2007", "76a", None)],
    ),
    (
        "mitä työttömyysturvalain (1290/2002) 1 luvun 5 §:ssä säädetään määritelmistä, 6 §:ssä"
        " yrittäjästä ja tämän lain 7 §:ssä",
        [("1290/2002", "1:5", None), ("1290/2002", "1:6", None), (OWN, "7", None)],
    ),
    (
        "lastensuojelulain (417/2007) 35 §:n mukaan. Edellä 10 §:ssä",
        [("417/2007", "35", None), (OWN, "10", None)],
    ),
    (
        "lastensuojelulain (417/2007) 35 §:n mukaan; 10 §:ssä",
        [("417/2007", "35", None), (OWN, "10", None)],
    ),
    # A short name given in passing.
    (
        "asiakastietojen käsittelystä annetun lain (703/2023), jäljempänä asiakastietolaki,"
        " 64 §:ssä; asiakastietolain 48 §:ssä",
        [("703/2023", "64", None), ("703/2023", "48", None)],
    ),
    # A repeal provision's amendment list (sampled from 731/2001 § 26).
    (
        "kansaneläkeasetuksen (594/1956) 1, 3 ja 12 a § sekä 2 luku, sellaisina kuin niistä"
        " ovat 5 § asetuksessa 461/1962, 12 § osaksi viimeksi mainitussa asetuksessa; sekä",
        [("594/1956", "1", None), ("594/1956", "3", None), ("594/1956", "12a", None)],
    ),
]


@pytest.mark.parametrize(("text", "expected"), FINNISH, ids=[t for t, _ in FINNISH])
def test_finnish_references(text: str, expected: list[Target]) -> None:
    parsed = parse(text)
    assert targets(parsed) == expected
    assert parsed.unresolved == ()


SWEDISH: list[tuple[str, list[Target]]] = [
    ("enligt 6 och 7 §", [(OWN, "6", None), (OWN, "7", None)]),
    ("enligt 7 a §", [(OWN, "7a", None)]),
    ("i 4 § 4 mom. i denna lag", [(OWN, "4", 4)]),
    ("enligt 10\u201312 §", [(OWN, "10", None), (OWN, "11", None), (OWN, "12", None)]),
    (
        "enligt 7 och 7 a\u20137 c §",
        [(OWN, "7", None), (OWN, "7a", None), (OWN, "7b", None), (OWN, "7c", None)],
    ),
    ("enligt 3 § ovan", [(OWN, "3", None)]),
    ("förvaltningslagen (434/2003)", [("434/2003", None, None)]),
    ("som avses i 50 § i förvaltningslagen (434/2003)", [("434/2003", "50", None)]),
    ("som avses i 34 § i förvaltningslagen", [("434/2003", "34", None)]),
    ("i 12 d § i lagen om Folkpensionsanstalten", [("731/2001", "12d", None)]),
    ("36 § 1 mom. 2 punkten i barnskyddslagen (417/2007)", [("417/2007", "36", 1)]),
    (
        "enligt 2 kap. 13 eller 14 § i lagen om utkomstskydd för arbetslösa (1290/2002)",
        [("1290/2002", "2:13", None), ("1290/2002", "2:14", None)],
    ),
    (
        "enligt 38 kap. 1 eller 2 § strafflagen (39/1889)",
        [("39/1889", "38:1", None), ("39/1889", "38:2", None)],
    ),
    (
        "som avses i 6 kap. 2 § i lagen om utkomstskydd för arbetslösa (1290/2002) och 8 § i det"
        " kapitlet",
        [("1290/2002", "6:2", None), ("1290/2002", "6:8", None)],
    ),
    (
        "som avses i 6 kap. 2 § i lagen om utkomstskydd för arbetslösa (1290/2002) och i 1 mom."
        " i den paragrafen",
        [("1290/2002", "6:2", None), ("1290/2002", "6:2", 1)],
    ),
    (
        "i 3 § i lagen om rehabiliterande arbetsverksamhet (189/2001) och 5 § i den lagen",
        [("189/2001", "3", None), ("189/2001", "5", None)],
    ),
    ("i 7 kap. i rättegångsbalken (4/1734)", [("4/1734", None, None)]),
    (
        "som avses i 7 och 9 c § i lagen angående vårdnad om barn och umgängesrätt (361/1983)",
        [("361/1983", "7", None), ("361/1983", "9c", None)],
    ),
    # A repeal provision's amendment list (sampled from 731/2001 § 26).
    (
        "i sjukförsäkringsförordningen av den 1 november 1963 (473/1963) 39 och 42 §,\n"
        "av dessa 39 § sådan den lyder delvis ändrad i förordning 1215/1996.",
        [("473/1963", "39", None), ("473/1963", "42", None)],
    ),
]


@pytest.mark.parametrize(("text", "expected"), SWEDISH, ids=[t for t, _ in SWEDISH])
def test_swedish_references(text: str, expected: list[Target]) -> None:
    parsed = parse(text, SWE)
    assert targets(parsed) == expected
    assert parsed.unresolved == ()


# --- What isn't stored ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "language", "kind"),
    [
        ("1 momentissa tarkoitettu", FIN, ResolvedKind.OWN_SECTION),
        ("1\u20133 kohdassa mainitut", FIN, ResolvedKind.OWN_SECTION),
        ("20 §:n 2 momentissa", FIN, ResolvedKind.OWN_SECTION),
        ("siitä säädetään 3 luvussa", FIN, ResolvedKind.OWN_CHAPTER),
        ("som avses i 1 mom.", SWE, ResolvedKind.OWN_SECTION),
        ("enligt 1 och 2 mom.", SWE, ResolvedKind.OWN_SECTION),
        ("i 3 kap.", SWE, ResolvedKind.OWN_CHAPTER),
    ],
)
def test_references_to_the_section_itself_or_its_own_chapter_are_counted_not_stored(
    text: str, language: Language, kind: ResolvedKind
) -> None:
    parsed = parse(text, language, key="20")
    assert parsed.targets == ()
    assert parsed.resolved == {kind: 1}


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("3 momentti on kumottu L:lla 9.12.2022/1023.", FIN),
        ("5 c § on kumottu L:lla 26.6.2015/815.", FIN),
        ("2 kohta oli väliaikaisesti voimassa 1.1.2023\u201331.12.2023 L:lla 1228/2022.", FIN),
        ("3 mom. har upphävts genom L 9.12.2022/1023.", SWE),
        ("4 mom. gällde temporärt 1.1.2023\u201331.12.2023 genom L 1228/2022.", SWE),
    ],
)
def test_editorial_notes_hold_no_references(text: str, language: Language) -> None:
    amending = anchor(text.split()[-1].rstrip("."), "1023/2022")
    parsed = parse(text, language, anchors=(amending,))
    assert parsed.targets == ()
    assert parsed.resolved == {}
    assert parsed.unresolved == ()


def test_a_note_line_is_skipped_and_the_rest_of_the_subsection_is_read() -> None:
    text = "Siitä säädetään 7 §:ssä.\n2 kohta on kumottu L:lla 9.12.2022/1023."
    assert targets(parse(text)) == [(OWN, "7", None)]


# --- Unresolved: counted, never guessed ----------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "language", "kind"),
    [
        ("opintotukilain 14 §:ssä", FIN, Unresolved.NAMED_ACT),
        ("kuntouttavasta työtoiminnasta annetun lain 3 §:ssä", FIN, Unresolved.NAMED_ACT),
        ("oikeudenkäymiskaaren 11 luvussa", FIN, Unresolved.NAMED_ACT),
        ("valtioneuvoston asetuksen 3 §:ssä", FIN, Unresolved.NAMED_ACT),
        ("mainitun lain 5 §:ssä", FIN, Unresolved.ANAPHORA),
        ("mainitun luvun 2 §:ssä", FIN, Unresolved.ANAPHORA),
        ("enligt 11 kap. i rättegångsbalken", SWE, Unresolved.NAMED_ACT),
        ("i 3 § i lagen om studiestöd", SWE, Unresolved.NAMED_ACT),
        ("5 § i den lagen", SWE, Unresolved.ANAPHORA),
        ("8 § i det kapitlet", SWE, Unresolved.ANAPHORA),
    ],
)
def test_an_unresolved_reference_is_counted_and_not_guessed(
    text: str, language: Language, kind: Unresolved
) -> None:
    parsed = parse(text, language)
    assert parsed.targets == ()
    assert [u.kind for u in parsed.unresolved] == [kind]
    assert parsed.resolved == {}


def test_anaphora_after_an_unresolved_act_stays_unresolved() -> None:
    parsed = parse(
        "hallintolain (434/2003) 6 §:ssä, opintotukilain 14 §:ssä ja mainitun lain 3 §:ssä"
    )
    assert targets(parsed) == [("434/2003", "6", None)]
    assert [u.kind for u in parsed.unresolved] == [Unresolved.NAMED_ACT, Unresolved.ANAPHORA]


def test_a_corpus_act_named_alone_is_a_target_and_the_antecedent_of_mainitun_lain() -> None:
    text = (
        "Tiedoksiannosta säädetään sähköisestä asioinnista viranomaistoiminnasta annetussa laissa."
        " Mainitun lain 19 §:n 2 momentissa säädetystä poiketen"
    )
    assert targets(parse(text)) == [("13/2003", "19", 2)]
    assert targets(parse("siitä säädetään hallintolaissa")) == [("434/2003", None, None)]


def test_an_act_named_without_a_number_ends_an_earlier_act_s_anaphora() -> None:
    text = "hallintolain (434/2003) mukaan; sosiaalihuoltolaissa säädetään. Mainitun lain 5 §:ssä"
    parsed = parse(text)
    assert targets(parsed) == [("434/2003", None, None)]
    assert [u.kind for u in parsed.unresolved] == [Unresolved.ANAPHORA]


def test_a_swedish_name_read_without_its_number_is_recalled_by_prefix() -> None:
    text = (
        "Vad som i lagen om statistikväsendet vid forsknings- och utvecklingscentralen (409/2001)"
        " föreskrivs gäller. Vad som i lagen om statistikväsendet vid forsknings- och"
        " utvecklingscentralen föreskrivs om 2 § 2 och 3 mom. i den lagen gäller också."
    )
    assert targets(parse(text, SWE)) == [("409/2001", "2", 2), ("409/2001", "2", 3)]


def test_list_items_take_the_act_and_chapter_that_end_the_list_s_introduction() -> None:
    text = (
        "Yleistukeen sovelletaan, mitä säädetään työttömyysturvalain (1290/2002) 2 luvun:\n"
        "1) 1 §:ssä työttömästä työnhakijasta;\n2) 4 §:ssä muusta työstä;\n"
        "3) tämän lain 12 §:ssä tarkoitetusta tuesta."
    )
    assert targets(parse(text)) == [
        ("1290/2002", "2:1", None),
        ("1290/2002", "2:4", None),
        (OWN, "12", None),
    ]
    # A list whose introduction doesn't end in a run: the items are the citing act's.
    text = "Tuloina ei oteta huomioon:\n1) 7 §:ssä tarkoitettuja menoja;\n2) 8 §:ssä tarkoitettuja"
    assert targets(parse(text)) == [(OWN, "7", None), (OWN, "8", None)]


def test_an_unresolved_run_ends_earlier_chapters_and_sections_as_antecedents() -> None:
    text = (
        "työttömyysturvalain (1290/2002) 6 luvun 3 §:ssä. Opintotukilain 2 luvun 5 §:ssä ja"
        " mainitun luvun 3 §:ssä"
    )
    parsed = parse(text)
    assert targets(parsed) == [("1290/2002", "6:3", None)]
    assert [u.kind for u in parsed.unresolved] == [Unresolved.NAMED_ACT, Unresolved.ANAPHORA]
    text = (
        "6 kap. 3 § i lagen om utkomstskydd för arbetslösa (1290/2002), 3 kap. 5 § i lagen om"
        " studiestöd och 8 § i det kapitlet"
    )
    parsed = parse(text, SWE)
    assert targets(parsed) == [("1290/2002", "6:3", None)]
    assert [u.kind for u in parsed.unresolved] == [Unresolved.NAMED_ACT, Unresolved.ANAPHORA]


def test_a_section_the_citing_act_doesnt_have_is_unresolved() -> None:
    text = "som avses i 35 § och 36 § 1 mom. och som avses i 76 a § i barnskyddslagen (417/2007)"
    parsed = parse(text, SWE, order=("1", "2", "20", "36a"))
    assert targets(parsed) == [("417/2007", "76a", None)]
    assert [u.kind for u in parsed.unresolved] == [Unresolved.NO_SECTION] * 2


def test_words_ending_like_a_law_aren_t_acts() -> None:
    text = (
        "työttömyysturvalain (1290/2002) 3 §:ssä tarkoitettu sellainen tuki ja mainitun lain"
        " 5 §:ssä"
    )
    assert targets(parse(text)) == [("1290/2002", "3", None), ("1290/2002", "5", None)]
    assert parse("Hallintoasiassa ja hallintolainkäyttöasiassa sovelletaan").targets == ()
    text = "5 § i lagen om studiestöd (65/1994); förslagen och underlagen enligt 6 § i den lagen"
    assert targets(parse(text, SWE)) == [("65/1994", "5", None), ("65/1994", "6", None)]


def test_a_finlex_ref_over_a_name_alone_counts_once() -> None:
    text = "siitä säädetään sosiaalihuoltolaissa"
    parsed = parse(text, anchors=(anchor("sosiaalihuoltolaissa", "1301/2014"),))
    assert targets(parsed) == [("1301/2014", None, None)]
    assert parsed.resolved == {ResolvedKind.ACT: 1}


def test_odd_runs() -> None:
    # A subsection without a number keeps the section whole.
    assert targets(parse("7 §:n momentissa")) == [(OWN, "7", None)]
    # A year isn't a section; "lukukauden" isn't a chapter.
    assert targets(parse("vuonna 2015, 7 §:n mukaan")) == [(OWN, "7", None)]
    assert parse("2 lukukauden ajalta").resolved == {}
    # A range that can't be expanded leaves the rest of its run.
    parsed = parse("hallintolain (434/2003) 5 §:ssä ja 12\u201310 §:ssä sekä 3 §:ssä")
    assert targets(parsed) == [("434/2003", "5", None), ("434/2003", "3", None)]
    assert [u.kind for u in parsed.unresolved] == [Unresolved.RANGE]
    # The same section twice: the subsection goes to the last one.
    assert targets(parse("7 ja 7 §:n 2 momentissa")) == [(OWN, "7", None), (OWN, "7", 2)]


def test_a_short_name_given_with_an_act_named_alone_is_remembered() -> None:
    text = (
        "asiakastietojen käsittelystä annetussa laissa (703/2023), jäljempänä asiakastietolaki,"
        " säädetään. Asiakastietolain 48 §:ssä"
    )
    assert targets(parse(text)) == [("703/2023", "48", None)]


def test_a_bare_section_continuing_an_unresolved_act_is_unresolved_too() -> None:
    parsed = parse("sosiaalihuoltolain 41 §:ssä säädetään yhteistyöstä ja 35 §:ssä yhteydenotosta")
    assert parsed.targets == ()
    assert [u.kind for u in parsed.unresolved] == [Unresolved.NAMED_ACT, Unresolved.NAMED_ACT]


def test_a_reference_marked_by_a_finlex_ref_takes_the_ref_s_act() -> None:
    text = "jollei teko ole rangaistava rikoslain 40 luvun 5 §:n mukaan"
    parsed = parse(text, anchors=(anchor("rikoslain 40 luvun 5 §:n", "39/1889"),))
    assert targets(parsed) == [("39/1889", "40:5", None)]


def test_a_finlex_ref_to_an_act_alone_is_a_row_without_a_section() -> None:
    text = "mitä siitä oikeudenkäymiskaaren 11 luvussa säädetään"
    parsed = parse(text, anchors=(anchor("oikeudenkäymiskaaren 11 luvussa", "4/1734"),))
    assert targets(parsed) == [("4/1734", None, None)]
    assert parsed.unresolved == ()


def test_references_and_memory_run_across_the_subsections_of_one_wording() -> None:
    parsed = parse_references(
        ("työttömyysturvalain (1290/2002) 3 §:ssä", "mainitun lain 5 §:ssä"),
        language=FIN,
        statute_id=OWN,
        section_key="20",
    )
    assert targets(parsed) == [("1290/2002", "3", None), ("1290/2002", "5", None)]


# --- Ranges --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("start", "end", "order", "expected"),
    [
        ("10", "12", (), ["10", "11", "12"]),
        ("7a", "7c", (), ["7a", "7b", "7c"]),
        ("7", "7c", (), ["7", "7a", "7b", "7c"]),
        ("7a", "9", (), ["7a", "8", "9"]),
        # The act's own keys in document order include its lettered sections.
        ("10", "12", ("9", "10", "11", "11a", "12", "13"), ["10", "11", "11a", "12"]),
        # An end the order doesn't know falls back to numbers.
        ("10", "12", ("9", "10", "11"), ["10", "11", "12"]),
        ("12", "10", (), None),
        ("7aa", "7ac", (), None),
    ],
)
def test_ranges(start: str, end: str, order: tuple[str, ...], expected: list[str] | None) -> None:
    assert expand_range(start, end, order) == expected


def test_a_range_in_this_act_uses_its_own_keys() -> None:
    parsed = parse("10\u201312 §:ssä", order=("10", "11", "11a", "12"))
    assert [t.section_key for t in parsed.targets] == ["10", "11", "11a", "12"]


def test_a_range_that_cant_be_expanded_is_unresolved() -> None:
    parsed = parse("12\u201310 §:ssä")
    assert parsed.targets == ()
    assert [u.kind for u in parsed.unresolved] == [Unresolved.RANGE]


# --- Decisions' legal_basis ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "language", "expected"),
    [
        ("Laki yleisestä asumistuesta (938/2014) 17 §", FIN, [("938/2014", "17", None)]),
        ("Laki toimeentulotuesta (1412/1997) 7 a §", FIN, [("1412/1997", "7a", None)]),
        ("Lagen om allmänt bostadsbidrag (938/2014) 7 §", SWE, [("938/2014", "7", None)]),
        ("Laki yleisestä asumistuesta 22 §", FIN, [("938/2014", "22", None)]),
        ("Hallintolaki 49 a §", FIN, [("434/2003", "49a", None)]),
        ("Lag om utkomststöd 7 a §", SWE, [("1412/1997", "7a", None)]),
    ],
)
def test_legal_basis_resolves_through_the_same_parser(
    text: str, language: Language, expected: list[Target]
) -> None:
    parsed = parse(text, language, statute_id=None, key=None)
    assert targets(parsed) == expected


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("7 §", Unresolved.NO_ACT),
        ("Laki yleistuesta 2 luku 5 §", Unresolved.NAMED_ACT),
    ],
)
def test_legal_basis_without_a_known_act_is_unresolved(text: str, kind: Unresolved) -> None:
    parsed = parse(text, statute_id=None, key=None)
    assert parsed.targets == ()
    assert [u.kind for u in parsed.unresolved] == [kind]


def test_the_name_table_covers_exactly_the_corpus_acts() -> None:
    assert {statute_id for statute_id, _ in ACT_NAMES} == set(STATUTES)
    assert {language for _, language in ACT_NAMES} == set(Language)


# --- Sampled from the recorded fixtures ----------------------------------------------------------

# (statute, language, section key, excerpt of that section's text, targets, unresolved kinds),
# each checked by hand against its text (2026-10-28).
SAMPLES: list[tuple[str, Language, str, str, list[Target], list[Unresolved]]] = [
    (
        "48/2026",
        FIN,
        "7",
        "mitä säädetään työttömyysturvalain 2 luvun:\n1) 1 §:ssä työttömästä työnhakijasta;\n"
        "2) 4 §:ssä muusta kuin työsuhteessa tehdystä työstä;",
        [],
        [Unresolved.NAMED_ACT] * 3,
    ),
    (
        "1412/1997",
        SWE,
        "11",
        "som avses i 35 § och 36 § 1 mom. 2 punkten och sådant ekonomiskt stöd för tryggande av"
        " boende och försörjning i eftervården som avses i 76 a § i barnskyddslagen (417/2007)",
        [("417/2007", "76a", None)],
        [Unresolved.NO_SECTION] * 2,
    ),
    (
        "48/2026",
        FIN,
        "19",
        "kotoutumisen edistämisestä annetun lain (681/2023) 28\u201331 §:ssä tarkoitetun"
        " omaehtoisen luku- ja kirjoitustaidon opiskelun aikana ei sovelleta tämän lain 12 §:ää",
        [
            ("681/2023", "28", None),
            ("681/2023", "29", None),
            ("681/2023", "30", None),
            ("681/2023", "31", None),
            ("48/2026", "12", None),
        ],
        [],
    ),
    (
        "1412/1997",
        SWE,
        "5a",
        "med stöd av 44 och 46 § samt 51 § 1 mom. i lagen om främjande av integration (1386/2010)",
        [("1386/2010", "44", None), ("1386/2010", "46", None), ("1386/2010", "51", 1)],
        [],
    ),
    (
        "1412/1997",
        FIN,
        "9",
        "elä 3 §:n 1 momentin mukaisissa avioliitonomaisissa olosuhteissa",
        [("1412/1997", "3", 1)],
        [],
    ),
    (
        "1412/1997",
        FIN,
        "11",
        "lastensuojelulain (417/2007) 35 §:ssä ja 36 §:n 1 momentin 2 kohdassa tarkoitettua"
        " taloudellista tukea sekä 76 a §:ssä",
        [("417/2007", "35", None), ("417/2007", "36", 1), ("417/2007", "76a", None)],
        [],
    ),
    (
        "1412/1997",
        FIN,
        "11",
        "opintotukilain (65/1994) 11 §:n 7 momentin mukaan",
        [("65/1994", "11", 7)],
        [],
    ),
    (
        "938/2014",
        FIN,
        "22",
        "kun asumistuki maksetaan vuokranantajalle 25 §:n 2 momentin perusteella",
        [("938/2014", "25", 2)],
        [],
    ),
    (
        "1412/1997",
        SWE,
        "24",
        "med stöd av 5 a\u20135 d § får inte överklagas",
        [
            ("1412/1997", "5a", None),
            ("1412/1997", "5b", None),
            ("1412/1997", "5c", None),
            ("1412/1997", "5d", None),
        ],
        [],
    ),
    (
        "1412/1997",
        FIN,
        "24",
        "niin kuin hallintolainkäyttölaissa (586/1996) säädetään",
        [("586/1996", None, None)],
        [],
    ),
    (
        "731/2001",
        SWE,
        "2b",
        "Bestämmelser om skadestånd finns i skadeståndslagen (412/1974).",
        [("412/1974", None, None)],
        [],
    ),
    (
        "938/2014",
        SWE,
        "2",
        "enligt lagen om tillämpning av lagstiftningen om bosättningsbaserad social trygghet"
        " (1573/1993)",
        [("1573/1993", None, None)],
        [],
    ),
    (
        "1412/1997",
        SWE,
        "16",
        "som avses i 7 a § i denna lag",
        [("1412/1997", "7a", None)],
        [],
    ),
    (
        "731/2001",
        FIN,
        "14",
        "tämän lain 12 a §:ssä tarkoitettuun eläkevastuurahastoon",
        [("731/2001", "12a", None)],
        [],
    ),
    (
        "938/2014",
        SWE,
        "46",
        "Utöver vad som föreskrivs i 29 § 3 mom. i lagen om offentlighet i myndigheternas"
        " verksamhet (621/1999) har Folkpensionsanstalten rätt att, under de förutsättningar som"
        " anges i det momentet, med hjälp av en teknisk anslutning få sekretessbelagda uppgifter"
        " enligt 42 § 1 mom. samt 43 och 44 § i denna lag.",
        [
            ("621/1999", "29", 3),
            ("938/2014", "42", 1),
            ("938/2014", "43", None),
            ("938/2014", "44", None),
        ],
        [],
    ),
    (
        "1412/1997",
        FIN,
        "17",
        "sosiaalihuollon asiakkaan asemasta ja oikeuksista annetun lain (812/2000) 11\u201313"
        " §:ssä säädetään",
        [("812/2000", "11", None), ("812/2000", "12", None), ("812/2000", "13", None)],
        [],
    ),
    (
        "731/2001",
        SWE,
        "12g",
        "enligt 43, 44 och 44 a § i lagen om pensionsstiftelser (1774/1995)",
        [("1774/1995", "43", None), ("1774/1995", "44", None), ("1774/1995", "44a", None)],
        [],
    ),
    (
        "1412/1997",
        SWE,
        "4",
        "som avses i 6 § socialvårdslagen (710/1982)",
        [("710/1982", "6", None)],
        [],
    ),
    (
        "731/2001",
        SWE,
        "14",
        "enligt 153 § i lagen om pension för arbetstagare (395/2006)",
        [("395/2006", "153", None)],
        [],
    ),
    (
        "1412/1997",
        FIN,
        "5a",
        "Kansaneläkelaitoksesta annetun lain (731/2001) 12 d §:ssä tarkoitettuun sosiaaliturvan"
        " yleisrahastoon",
        [("731/2001", "12d", None)],
        [],
    ),
    (
        "731/2001",
        FIN,
        "11",
        "valtion virkamieslain (750/1994) 8 a, 26 ja 40 §:ssä säädetään mainitun lain 26 §:n 4"
        " kohdassa",
        [("750/1994", "8a", None), ("750/1994", "26", None), ("750/1994", "40", None)],
        [],
    ),
    (
        "48/2026",
        FIN,
        "6",
        "mitä työttömyysturvalain 1 luvun 8 a §:n 2 ja 3 momentissa sekä 8 b §:ssä säädetään"
        " oikeudesta ansiopäivärahaan, jos työssäoloehdon täyttäneen henkilön yleistukea"
        " rahoitetaan tämän lain 50 §:n 2 momentissa",
        [("48/2026", "50", 2)],
        [Unresolved.NAMED_ACT],
    ),
    (
        "731/2001",
        FIN,
        "20a",
        "sähköisestä asioinnista viranomaistoiminnasta annetussa laissa. Mainitun lain 19 §:n 2"
        " momentissa säädetystä poiketen",
        [("13/2003", "19", 2)],
        [],
    ),
    (
        "1412/1997",
        FIN,
        "10",
        "kuntouttavasta työtoiminnasta annetun lain (189/2001) 3 §:ssä tarkoitettu",
        [("189/2001", "3", None)],
        [],
    ),
]


@pytest.mark.parametrize(
    ("statute_id", "language", "key", "excerpt", "expected", "unresolved"),
    SAMPLES,
    ids=[f"{s} {lang} {k}" for s, lang, k, *_ in SAMPLES],
)
def test_references_sampled_from_the_fixtures(
    statute_id: str,
    language: Language,
    key: str,
    excerpt: str,
    expected: list[Target],
    unresolved: list[Unresolved],
) -> None:
    history = recorded_history(statute_id, language)
    wording = next(w for w in history.of(key) if any(excerpt in s for s in w.subsections))
    parsed = parse_references(
        (excerpt,),
        language=language,
        statute_id=statute_id,
        section_key=key,
        anchors=wording.refs,
        section_order=key_order(history),
    )
    assert targets(parsed) == expected
    assert [u.kind for u in parsed.unresolved] == unresolved


def test_at_least_twenty_samples() -> None:
    assert len(SAMPLES) >= 20


# --- The golden Kela decisions -------------------------------------------------------------------

# Golden decisions whose legal_basis doesn't resolve, with the reason (task 5.8 Notes).
GOLDEN_UNRESOLVED = {
    # 48/2026's title is "Yleistukilaki", the string gives no number, and its § 5 is in chapter 1.
    ("aleksi-yleistuki", "Laki yleistuesta 2 luku 5 §"): Unresolved.NAMED_ACT,
}


def test_golden_kela_decisions_legal_basis_resolves_to_corpus_sections() -> None:
    corpus_keys = {
        (statute_id, wording.id.key)
        for statute_id in STATUTES
        for language in Language
        for wording in recorded_history(statute_id, language).wordings
    }
    resolved: list[tuple[str, str, str]] = []
    failed: dict[tuple[str, str], Unresolved] = {}
    for document in load_golden(GOLDEN_DIR).values():
        if document.type is not DocumentType.KELA_DECISION or document.extraction is None:
            continue
        language = FIN if document.language == "fi" else SWE
        for text in document.extraction.get("legal_basis", []):
            parsed = parse(text, language, statute_id=None, key=None)
            for target in parsed.targets:
                assert (target.statute_id, target.section_key) in corpus_keys, text
                resolved.append((document.id, target.statute_id, target.section_key or ""))
            for missing in parsed.unresolved:
                failed[(document.id, text)] = missing.kind
    assert failed == GOLDEN_UNRESOLVED
    assert sorted(resolved) == [
        ("aleksi-housing-allowance-revised", "938/2014", "17"),
        ("aleksi-housing-allowance-revised", "938/2014", "22"),
        ("jari-toimeentulotuki", "1412/1997", "11"),
        ("jari-toimeentulotuki", "1412/1997", "7a"),
        ("mikael-bostadsbidrag", "938/2014", "7"),
        ("sanna-housing-allowance", "938/2014", "7"),
    ]
