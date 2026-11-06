"""PII redaction (ADR-0017): deterministic identifiers, then names and street addresses.

Every identity code uses an individual number in the 900-999 test range, and every IBAN is a
published example or one of the synthetic documents' (task 3.3). Check characters were computed
with `raindeer.evals.documents.identifiers`, an independent implementation.
"""

import pytest

from raindeer.domain.claims import TextRun
from raindeer.evals.agents.claims import load_claims
from raindeer.evals.agents.questions import load_questions
from raindeer.security import pii
from raindeer.security.pii import (
    Placeholder,
    RedactedText,
    RedactionModelMissingError,
    is_valid_hetu,
    is_valid_iban,
    redact,
    redact_identifiers,
)

# --- henkilötunnus ---------------------------------------------------------------------------

# One per century sign, the 2023 additions (Y X W V U, B C D E F) included.
VALID_HETUS = [
    "150385+9312",
    "010190-901R",
    "010594Y9021",
    "241299X903U",
    "300670W904D",
    "050555V905M",
    "290248U906X",
    "010105A9070",
    "311208B9081",
    "290212C909R",
    "150623D910T",
    "010124E9111",
    "071025F912E",
]

# The same codes with the next check character: wrong checksum.
WRONG_CHECKSUM_HETUS = [
    "150385+9313",
    "010190-901S",
    "010594Y9022",
    "241299X903V",
    "300670W904E",
    "050555V905N",
    "290248U906Y",
    "010105A9071",
    "311208B9082",
    "290212C909S",
    "150623D910U",
    "010124E9112",
    "071025F912F",
]


@pytest.mark.parametrize("hetu", VALID_HETUS)
def test_valid_hetu_is_redacted(hetu: str) -> None:
    assert is_valid_hetu(hetu)
    assert redact_identifiers(f"Hakija {hetu}, Tampere") == "Hakija [HETU], Tampere"


@pytest.mark.parametrize("hetu", WRONG_CHECKSUM_HETUS)
def test_hetu_with_wrong_checksum_is_kept(hetu: str) -> None:
    assert not is_valid_hetu(hetu)
    assert redact_identifiers(f"Hakija {hetu}") == f"Hakija {hetu}"


@pytest.mark.parametrize(
    "hetu",
    [
        "310290-9139",  # 31 February, checksum valid
        "290223A914R",  # 29 February 2023, not a leap year
        "010190G901R",  # not a century sign
        "010190-90R",  # too short
    ],
)
def test_hetu_with_impossible_date_or_shape_is_kept(hetu: str) -> None:
    assert not is_valid_hetu(hetu)
    assert redact_identifiers(hetu) == hetu


def test_hetu_on_a_leap_day_and_in_lowercase_is_redacted() -> None:
    assert redact_identifiers("290224A9151") == "[HETU]"
    # OCR may lower the letters; over-redaction is the safe side.
    assert redact_identifiers("hetu 010190-901r.") == "hetu [HETU]."


def test_hetu_inside_a_longer_token_is_kept() -> None:
    assert redact_identifiers("X010190-901R") == "X010190-901R"
    assert redact_identifiers("1010190-901R") == "1010190-901R"


# --- IBAN ------------------------------------------------------------------------------------

VALID_IBANS = [
    "FI21 1234 5600 0007 85",
    "FI2112345600000785",
    "FI66 9710 0078 9012 37",
    "DE89 3704 0044 0532 0130 00",
    "GB82 WEST 1234 5698 7654 32",
]


@pytest.mark.parametrize("iban", VALID_IBANS)
def test_valid_iban_is_redacted(iban: str) -> None:
    assert is_valid_iban(iban)
    assert redact_identifiers(f"Tilille {iban} viimeistään") == "Tilille [IBAN] viimeistään"


@pytest.mark.parametrize(
    "iban",
    [
        "FI21 1234 5600 0007 86",
        "FI2112345600000786",
        "DE89 3704 0044 0532 0130 01",
        "GB82 WEST 1234 5698 7654 33",
    ],
)
def test_iban_failing_mod_97_is_kept(iban: str) -> None:
    assert not is_valid_iban(iban)
    assert redact_identifiers(f"Tilille {iban}") == f"Tilille {iban}"


def test_iban_followed_by_a_capitalised_word_keeps_the_word() -> None:
    # The grouped pattern would take "VIIT" as a fifth group; the valid prefix wins.
    assert redact_identifiers("FI21 1234 5600 0007 85 VIITE 24117") == "[IBAN] VIITE 24117"


def test_lowercase_iban_is_redacted() -> None:
    # OCR may lower the letters, as with the henkilötunnus.
    assert redact_identifiers("tili fi21 1234 5600 0007 85.") == "tili [IBAN]."


def test_iban_digits_never_become_phone_numbers() -> None:
    # "0007 85" and "1234 5600" alone look like phone groups; the IBAN goes first.
    assert redact_identifiers("FI21 1234 5600 0007 85") == "[IBAN]"


# --- phone numbers ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "phone",
    [
        "+358 40 123 4567",
        "+358401234567",
        "+358 (0)40 123 4567",
        "+358 9 1234 5678",
        "00358 40 123 4567",
        "040 123 4567",
        "040-1234567",
        "0401234567",
        "040 1234 567",
        "09 1234 5678",
        "(09) 123 4567",
        "03 919 2000",
        "020 692 211",
    ],
)
def test_finnish_phone_number_is_redacted(phone: str) -> None:
    assert redact_identifiers(f"Puh. {phone}, ma-pe") == "Puh. [PHONE], ma-pe"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Puh.0401234567", "Puh.[PHONE]"),
        ("Virtanen,040 123 4567", "Virtanen,[PHONE]"),
    ],
)
def test_phone_number_right_after_a_word_and_a_dot_or_comma_is_redacted(
    text: str, expected: str
) -> None:
    assert redact_identifiers(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # The first match takes both numbers; the rest after the first is searched again.
        ("040 123 4567 050 765 4321", "[PHONE] [PHONE]"),
        ("0401234567 0501234567", "[PHONE] [PHONE]"),
        ("Puh. 040 123 4567 09 876 5432 fax", "Puh. [PHONE] [PHONE] fax"),
        ("BE68 5390 0754 7034 FI21 1234 5600 0007 85", "[IBAN] [IBAN]"),
    ],
)
def test_two_identifiers_in_a_row_are_both_redacted(text: str, expected: str) -> None:
    assert redact_identifiers(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "1.9.2026-31.8.2027",  # dates
        "01.09.2026",
        "1 234,56 euroa",  # amount
        "720,00 €",
        "33100 Tampere",  # postal code
        "Viitenumero 24117 00035",  # reference number
        "Y-tunnus 0246246-0",  # business id
        "Päätösnumero 2026/123456",
        "040 12",  # too few digits
        "Hinta 1,040 123 kpl",  # after a digit and a comma
    ],
)
def test_dates_amounts_and_codes_are_not_phone_numbers(text: str) -> None:
    assert redact_identifiers(text) == text


# --- email -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "email",
    [
        "laskutus@example.net",
        "aleksi.niemela@example.com",
        "matti+kela@sub.example.fi",
        "pirjo_lehtonen-99@example.org",
    ],
)
def test_email_address_is_redacted(email: str) -> None:
    assert redact_identifiers(f"Sähköposti: {email}.") == "Sähköposti: [EMAIL]."


def test_text_without_identifiers_is_unchanged() -> None:
    text = "Asumistuki on 412,00 euroa kuukaudessa ajalla 1.9.2026-31.8.2027."
    assert redact_identifiers(text) == text


# --- RedactedText ----------------------------------------------------------------------------


def test_redacted_text_cannot_be_constructed_outside_the_redactor() -> None:
    with pytest.raises(TypeError):
        RedactedText("plain")  # type: ignore[call-arg]


def test_changing_redacted_text_gives_a_plain_string() -> None:
    redacted = redact("Asumistuki myönnetään.")
    assert isinstance(redacted, RedactedText)
    assert type(redacted + " Lisäys") is str
    assert type(f"Ohje: {redacted}") is str
    assert type(redacted.upper()) is str


# --- names and street addresses (Presidio, Finnish spaCy model) ------------------------------

# Hand-written Finnish samples; every person and street is fictional. The names are placed in
# the forms letters use: first name first, surname first, inflected, hyphenated, all capitals.
NAME_SAMPLES: list[tuple[str, list[str]]] = [
    ("Aleksi Niemelä\nKalevantie 41 B 23\n33100 Tampere", ["Aleksi Niemelä"]),
    (
        "Päätös asumistuesta. Hakija: Niemelä Aleksi. Asumistuki myönnetään ajalle "
        "1.9.2026\N{EN DASH}31.8.2027.",
        ["Niemelä Aleksi"],
    ),
    (
        "Vuokranantaja Pirjo Lehtonen on ilmoittanut, että vuokra maksetaan Pirjo Lehtoselle "
        "kuukauden 5. päivään mennessä.",
        ["Pirjo Lehtonen", "Pirjo Lehtoselle"],
    ),
    (
        "Vuokralainen: Sanna Mäkinen, Hämeenkatu 5 A 12, 33200 Tampere. Vuokra on 720,00 euroa "
        "kuukaudessa.",
        ["Sanna Mäkinen"],
    ),
    (
        "Työntekijä: Mikko Korhonen\nOsoite: Rautatienkatu 10 as. 4, 15110 Lahti\n"
        "Palkkajakso 1.8.2026\N{EN DASH}31.8.2026",
        ["Mikko Korhonen"],
    ),
    (
        "Hei Matti Virtanen, olemme käsitelleet hakemuksesi. Lisätietoja antaa Kelan "
        "asiakaspalvelu.",
        ["Matti Virtanen"],
    ),
    (
        "Puoliso Jari Heikkinen asuu samassa taloudessa osoitteessa Mäntypolku 2 B 8, "
        "40100 Jyväskylä.",
        ["Jari Heikkinen"],
    ),
    ("Allekirjoitus: Liisa Laine, Koivukuja 7, 90100 Oulu", ["Liisa Laine"]),
    (
        "Päätös on lähetetty Aino-Maria Järvisen asiamiehelle Timo Salolle.",
        ["Aino-Maria Järvisen", "Timo Salolle"],
    ),
    ("Maksun saaja: VIRTANEN MATTI\nRANTARAITTI 14 C 3\n00180 HELSINKI", ["VIRTANEN MATTI"]),
]

ADDRESS_SAMPLES: list[tuple[str, list[str]]] = [
    ("Aleksi Niemelä\nKalevantie 41 B 23\n33100 Tampere", ["Kalevantie 41 B 23"]),
    ("Vuokralainen: Sanna Mäkinen, Hämeenkatu 5 A 12, 33200 Tampere.", ["Hämeenkatu 5 A 12"]),
    ("Osoite: Rautatienkatu 10 as. 4, 15110 Lahti", ["Rautatienkatu 10 as. 4"]),
    ("osoitteessa Mäntypolku 2 B 8, 40100 Jyväskylä.", ["Mäntypolku 2 B 8"]),
    ("Allekirjoitus: Liisa Laine, Koivukuja 7, 90100 Oulu", ["Koivukuja 7"]),
    ("Maksun saaja: VIRTANEN MATTI\nRANTARAITTI 14 C 3\n00180 HELSINKI", ["RANTARAITTI 14 C 3"]),
    ("Asunto: Pellervontie 3 C, 00610 Helsinki", ["Pellervontie 3 C"]),
    ("Kohde: Kauppakuja 7 90100 Oulu", ["Kauppakuja 7"]),
    # Owner, task 7.3b: the synthetic Swedish decision's street.
    ("Mikael Lindqvist\nHandelsesplanaden 18 B 9\n65100 Vasa", ["Handelsesplanaden 18 B 9"]),
    ("Osoite: Pohjoisesplanadi 11 A 3, 00100 Helsinki", ["Pohjoisesplanadi 11 A 3"]),
]


def _words(value: str) -> list[str]:
    return value.split()


@pytest.mark.parametrize(("text", "names"), NAME_SAMPLES)
def test_every_placed_name_is_redacted(text: str, names: list[str]) -> None:
    redacted = redact(text)
    for name in names:
        for word in _words(name):
            assert word not in redacted, (word, redacted)
    assert Placeholder.NAME in redacted


@pytest.mark.parametrize(("text", "addresses"), ADDRESS_SAMPLES)
def test_every_placed_street_address_is_redacted(text: str, addresses: list[str]) -> None:
    redacted = redact(text)
    for address in addresses:
        street = _words(address)[0]
        assert street not in redacted, (street, redacted)
    assert Placeholder.ADDRESS in redacted


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("Kalevantie 41 B 23\n33100 Tampere", "33100 Tampere"),
        ("Hämeenkatu 5 A 12, 33200 Tampere.", "33200 Tampere"),
        ("Koivukuja 7, 90100 Oulu", "90100 Oulu"),
        ("Kauppakuja 7 90100 Oulu", "90100 Oulu"),
        ("RANTARAITTI 14 C 3\n00180 HELSINKI", "00180 HELSINKI"),
        ("Vuokra-asunto sijaitsee Tampereella.", "Tampereella"),
    ],
)
def test_postal_code_and_municipality_are_kept(text: str, kept: str) -> None:
    assert kept in redact(text)


def test_redact_also_removes_identifiers() -> None:
    redacted = redact(
        "Hakija Aleksi Niemelä, 010190-901R, puh. 040 123 4567, aleksi@example.com, "
        "tili FI21 1234 5600 0007 85."
    )
    for placeholder in (
        Placeholder.NAME,
        Placeholder.HETU,
        Placeholder.PHONE,
        Placeholder.EMAIL,
        Placeholder.IBAN,
    ):
        assert placeholder in redacted
    assert "010190" not in redacted
    assert "4567" not in redacted


def test_all_caps_headings_and_organisations_survive_redaction() -> None:
    # ALL-CAPS words are title-cased for the model; headings must not become names.
    text = "PÄÄTÖS ASUMISTUESTA\nKELA PL 450\nVUOKRASOPIMUS"
    assert redact(text) == text


def test_a_missing_spacy_model_raises_instead_of_downloading(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import spacy.util

    monkeypatch.setattr(spacy.util, "is_package", lambda name: False)
    pii._analyzer.cache_clear()
    try:
        with pytest.raises(RedactionModelMissingError):
            redact("Aleksi Niemelä")
    finally:
        pii._analyzer.cache_clear()


def test_amounts_dates_and_benefit_terms_survive_redaction() -> None:
    text = "Yleistuki on 1 234,56 euroa kuukaudessa ajalla 1.9.2026\N{EN DASH}31.8.2027. Kela."
    assert redact(text) == text


# The decision JSON the agents read (task 7.12): the model tags this start date as a name.
DECISION_JSON = (
    '{"period": {"value": {"start": "2026-09-01", "end": "2027-08-31"}, '
    '"provenance": "document"}, "decision_date": {"value": "2026-09-04"}}'
)


def test_an_iso_date_is_never_a_name() -> None:
    # ADR-0017 amendment 2026-11-05 (owner, task 7.12).
    assert redact(DECISION_JSON) == DECISION_JSON
    assert redact('{"start": "2026-09-01"}') == '{"start": "2026-09-01"}'


def test_a_name_next_to_an_iso_date_is_still_redacted() -> None:
    redacted = redact('{"name": "Jari Salonen", "start": "2026-09-01"}')
    assert "Salonen" not in redacted
    assert "2026-09-01" in redacted


# --- statute and company names kept (task 7.3, ADR-0017 amendment 2026-11-02) ----------------

# Excerpts of the synthetic documents as intake sends them. The message's first line matters:
# "Ravintola Kalliola Oy" is tagged as a name only after "Payslip:".
DECISION_EXCERPT = (
    "Decision letter:\n\nTillämpade bestämmelser\n"
    "\N{EN DASH} Lagen om allmänt bostadsbidrag (938/2014) 7 §\n"
)
PAYSLIP_EXCERPT = (
    "Payslip:\n\nTEST · sivu 1\nRavintola Kalliola Oy\nY-tunnus TEST-0000006\n"
    "PALKKALASKELMA\nMaksupäivä 18.9.2026\nJari Salonen\n00530 Helsinki\n"
    "Työntekijä Jari Salonen"
)


def test_a_corpus_act_name_reaches_the_model() -> None:
    assert "Lagen om allmänt bostadsbidrag (938/2014) 7 §" in redact(DECISION_EXCERPT)


def test_a_company_name_reaches_the_model_and_the_employee_does_not() -> None:
    redacted = redact(PAYSLIP_EXCERPT)
    assert "Ravintola Kalliola Oy" in redacted
    assert "Salonen" not in redacted
    assert "Jari" not in redacted


@pytest.mark.parametrize(
    "text",
    [
        "Hakija Mikael Lindqvist. Lagen om allmänt bostadsbidrag (938/2014) 7 §",
        "Työnantaja: Ravintola Kalliola Oy, yhteyshenkilö Mikael Lindqvist",
        "Tmi Mikael Lindqvist\nY-tunnus TEST-0000009",
    ],
)
def test_a_person_beside_an_act_or_company_name_is_still_redacted(text: str) -> None:
    redacted = redact(text)
    assert "Mikael" not in redacted
    assert "Lindqvist" not in redacted


def _parts(text: str, name: str) -> list[str]:
    """What `redact` would replace of a name span covering `name` in `text`."""
    analysed = pii._title_case_capitals(text)
    start = text.index(name)
    parts = pii._name_parts(analysed, start, start + len(name), pii._act_name_ranges(analysed))
    return [text[part_start:part_end] for part_start, part_end in parts]


# The corpus acts' names as decisions and statutes write them (`corpus.references.ACT_NAMES`).
@pytest.mark.parametrize(
    "act_name",
    [
        "Laki yleisestä asumistuesta",
        "yleisestä asumistuesta annetun lain",
        "Lagen om allmänt bostadsbidrag",
        "lag om allmänt bostadsbidrag",
        "Hallintolain",
        "förvaltningslagen",
        "Laki toimeentulotuesta",
        "Lag om utkomststöd",
        "Yleistukilaki",
        "Lag om Folkpensionsanstalten",
        "kansaneläkelaitoksesta annetun lain",
    ],
)
def test_a_name_span_within_a_corpus_act_name_is_kept(act_name: str) -> None:
    assert _parts(f"Sovelletut säännökset: {act_name} 7 §", act_name) == []


@pytest.mark.parametrize("form", ["Oy", "Oyj", "Ab", "Abp", "Ky", "Kb"])
def test_a_name_span_ending_in_a_company_form_is_kept(form: str) -> None:
    text = f"Maksaja: Ravintola Kalliola {form}, TEST-0000006"
    assert _parts(text, f"Ravintola Kalliola {form}") == []
    # The model's span may stop before the form.
    assert _parts(text, "Ravintola Kalliola") == []


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("Palkan maksaa Ravintola Kalliola Oy:n kassa.", "Ravintola Kalliola"),
        ("Maksaja: RAVINTOLA KALLIOLA OY", "RAVINTOLA KALLIOLA"),
    ],
)
def test_inflected_and_capitalised_company_forms_count(text: str, name: str) -> None:
    assert _parts(text, name) == []


def test_a_company_named_after_a_person_is_kept() -> None:
    # Accepted with the rule (ADR-0017 amendment 2026-11-02): the form makes it a company's name.
    assert _parts("Maksaja: Jari Salonen Oy", "Jari Salonen") == []


@pytest.mark.parametrize("form", ["Tmi", "Ay", "Hb"])
def test_sole_trader_and_partnership_names_are_still_redacted(form: str) -> None:
    # Owner, task 7.3: such a name is often a person's.
    assert _parts(f"Maksaja: Salonen {form}", "Salonen") == ["Salonen"]
    assert _parts(f"Maksaja: {form} Jari Salonen", "Jari Salonen") == ["Jari Salonen"]


@pytest.mark.parametrize(
    ("text", "name", "redacted"),
    [
        # A person and an act name in one span: the person's part is still redacted.
        (
            "Hakija Mikael Lindqvist, Lagen om allmänt bostadsbidrag (938/2014) 7 §",
            "Mikael Lindqvist, Lagen om allmänt bostadsbidrag",
            ["Mikael Lindqvist"],
        ),
        # A span over two lines: the company's line is kept, the person's isn't.
        (
            "Iida Testilä\nKirjakauppa Esimerkki Oy",
            "Iida Testilä\nKirjakauppa Esimerkki",
            ["Iida Testilä"],
        ),
        (
            "Tillämpade bestämmelser\n\N{EN DASH} Lagen om allmänt bostadsbidrag (938/2014) 7 §",
            "Tillämpade bestämmelser\n\N{EN DASH} Lagen om allmänt bostadsbidrag",
            ["Tillämpade bestämmelser"],
        ),
    ],
)
def test_only_the_protected_part_of_a_name_span_is_kept(
    text: str, name: str, redacted: list[str]
) -> None:
    assert _parts(text, name) == redacted


def test_kept_lines_between_crlf_line_breaks_leave_the_persons_around_them() -> None:
    text = "Iida Testilä\r\nKirjakauppa Esimerkki Oy\r\nJari Salonen"
    assert _parts(text, text) == ["Iida Testilä", "Jari Salonen"]


def test_overlapping_kept_ranges_and_ones_reaching_outside_the_span() -> None:
    analysed = "Hakija Jari Salonen ja Iida Testilä"
    start, end = analysed.index("Hakija"), len(analysed)
    kept = [(0, 11), (5, 12), (19, 23)]
    parts = pii._name_parts(analysed, start, end, kept)
    assert [analysed[part_start:part_end] for part_start, part_end in parts] == [
        "Salonen",
        "Iida Testilä",
    ]


def test_a_name_span_with_nothing_protected_is_replaced_whole() -> None:
    assert _parts("Laskun päivämäärä 22.9.2026\r\n", "22.9.2026\r\n") == ["22.9.2026\r\n"]


# --- Swedish text (task 7.3b, ADR-0017 amendment 2026-11-06) --------------------------------

# Texts of the agent eval (`evals/golden/agents/`) whose words the Finnish model took for names.
SWEDISH_EVAL_TEXTS = [
    "Ändring i ett beslut om bostadsbidrag söks genom besvär hos besvärsnämnden för social "
    "trygghet.",
    "Den som får bostadsbidrag ska meddela FPA om hushållet byter bostad.",
    "Vem ska besvären riktas till, och vart skickar jag dem?",
    # Tagged by the Swedish model when "FPA" is title-cased like the Finnish model's input.
    "Måste jag meddela FPA om jag flyttar?",
]

# The synthetic Swedish decision's text layer (mikael-bostadsbidrag), as intake sends it.
SWEDISH_DECISION_EXCERPT = (
    "Decision letter:\n\nTEST \N{EN DASH} SYNTETISKT TESTDOKUMENT, INTE ETT VERKLIGT DOKUMENT\n"
    "TEST · sida 1\nFPA\nFolkpensionsanstalten\nBoendestöd\nBESLUT\n"
    "Beslutsdatum 11.6.2026\nMikael Lindqvist\n65100 Vasa\nAllmänt bostadsbidrag\n"
    "Sökande Mikael Lindqvist\nMotivering\n"
    "Bostadsbidragets belopp påverkas av hushållets inkomster, boendeutgifter, hushållets "
    "storlek och bostadens\nkommun. Hushållet består av en person.\n"
    "Som boendeutgift har hyran 640,00 € per månad beaktats. Vatten och värme ingår i hyran.\n"
    "Som inkomst har dina förvärvsinkomster beaktats.\n"
)

PERSONAS = [
    "Mikael Lindqvist",
    "Börje Holm",
    "Aleksi Niemelä",
    "Iida Testilä",
    "Jari Salonen",
    "Sanna Heikkilä",
    "Marjatta Koskinen",
    "Hanna Kivelä",
    "Noora Kallio",
    "Riikka Laine",
]

# A sentence's first words, after a preposition, in capitals, inflected, the surname alone.
SWEDISH_FRAMES = [
    "{name} har fått bostadsbidrag.",
    "Beslutet skickades till {name} den 12 juni.",
    "Mottagare: {NAME}",
    "Sökande {name}, 65100 Vasa",
    "Jag heter {name} och bor i Vasa.",
    "Hej, det är {first} här.",
    "{first}s ansökan godkändes.",
    "Kontakta {last} om beslutet.",
]

# Not regressions: the Finnish model alone, as before task 7.3b, missed these 7 too, and 16 more
# of the 80 (ADR-0017 amendment 2026-11-06). No sentence it redacted leaks now. Finnish names in
# Swedish sentences that neither model finds:
KNOWN_SWEDISH_MISSES = {
    ("Iida Testilä", 1),
    ("Iida Testilä", 5),
    ("Iida Testilä", 7),
    ("Jari Salonen", 7),
    ("Marjatta Koskinen", 7),
    # A sentence without a function word isn't told as Swedish and goes to the Finnish model.
    ("Börje Holm", 6),
    ("Iida Testilä", 6),
}


def _swedish_cases() -> list[tuple[str, list[str]]]:
    cases = []
    for name in PERSONAS:
        first, last = name.split()
        for index, frame in enumerate(SWEDISH_FRAMES):
            if (name, index) in KNOWN_SWEDISH_MISSES:
                continue
            text = frame.format(name=name, NAME=name.upper(), first=first, last=last)
            words = [word for word in (first, last) if word.lower() in text.lower()]
            cases.append((text, words))
    return cases


@pytest.mark.parametrize("text", SWEDISH_EVAL_TEXTS)
def test_the_words_of_swedish_text_reach_the_model(text: str) -> None:
    assert redact(text) == text


def test_the_swedish_decisions_terms_reach_the_model_and_the_applicant_does_not() -> None:
    redacted = redact(SWEDISH_DECISION_EXCERPT)
    for kept in ("Folkpensionsanstalten", "Boendestöd", "Som inkomst", "Bostadsbidragets"):
        assert kept in redacted
    assert "Mikael" not in redacted
    assert "Lindqvist" not in redacted


@pytest.mark.parametrize(("text", "words"), _swedish_cases())
def test_a_persons_name_in_swedish_text_is_still_redacted(text: str, words: list[str]) -> None:
    redacted = redact(text)
    for word in words:
        assert word.lower() not in redacted.lower(), redacted
    assert Placeholder.NAME in redacted


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("Mikael Lindqvist on saanut asumistukea.", ["Mikael", "Lindqvist"]),
        ("En ymmärrä, miksi Börje Holm sai päätöksen.", ["Börje", "Holm"]),
        ("Päätös lähetettiin Iida Testilälle.", ["Iida", "Testilä"]),
        ("Saaja: MARJATTA KOSKINEN", ["MARJATTA", "KOSKINEN"]),
    ],
)
def test_a_persons_name_in_finnish_text_is_still_redacted(text: str, words: list[str]) -> None:
    assert not pii._is_swedish(text)
    redacted = redact(text)
    for word in words:
        assert word not in redacted, redacted


@pytest.mark.parametrize(
    ("text", "swedish"),
    [
        ("Vem ska besvären riktas till, och vart skickar jag dem?", True),
        ("Den som får bostadsbidrag ska meddela FPA.", True),
        ("Ändring i ett beslut om bostadsbidrag söks genom besvär.", True),
        ("Asumistukipäätökseen voi hakea muutosta, jos päätös on väärä.", False),
        # "en" is Finnish too ("I don't"), so it isn't counted.
        ("En ymmärrä päätöstä.", False),
        ("Lag om allmänt bostadsbidrag on sovellettu laki, ja se on voimassa.", False),
        ("How do I appeal the decision?", False),
        ("", False),
    ],
)
def test_swedish_text_is_told_by_its_function_words(text: str, swedish: bool) -> None:
    assert pii._is_swedish(text) is swedish


def test_a_missing_swedish_model_raises_instead_of_downloading(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import spacy.util

    monkeypatch.setattr(spacy.util, "is_package", lambda name: name != pii._SWEDISH_MODEL)
    pii._swedish_pipeline.cache_clear()
    try:
        with pytest.raises(RedactionModelMissingError):
            redact("Vem ska besvären riktas till, och vart skickar jag dem?")
        # Finnish text doesn't need it.
        assert redact("Kela.") == "Kela."
    finally:
        pii._swedish_pipeline.cache_clear()


def _eval_texts() -> list[tuple[str, str, str]]:
    claims = [
        (
            claim.id,
            str(claim.language),
            "".join(
                part.text if isinstance(part, TextRun) else f"[{part.slot}]" for part in claim.parts
            ),
        )
        for claim in load_claims().claims
    ]
    questions = load_questions()
    asked = [
        (question.id, str(question.language), question.question)
        for question in [*questions.questions, *questions.out_of_scope]
    ]
    return claims + asked


def test_no_text_of_the_agent_eval_is_changed_by_redaction() -> None:
    # The golden claims and questions hold no names (task 7.8), so any change is a false positive.
    texts = _eval_texts()
    assert len(texts) >= 126
    changed = [(id_, redact(text)) for id_, _, text in texts if redact(text) != text]
    assert changed == []
    misread = [id_ for id_, language, text in texts if pii._is_swedish(text) != (language == "sv")]
    assert misread == []


# The decision JSON the agents read for Mikael (task 7.12's shape): its one Swedish function word
# is inside the act's name.
SWEDISH_DECISION_JSON = (
    '{"benefit": "housing_allowance", "period": {"value": {"start": "2026-07-01", "end": null}}, '
    '"amount": {"value": {"cents": 29600, "currency": "EUR"}, "provenance": "document"}, '
    '"legal_basis": ["Lagen om allmänt bostadsbidrag (938/2014) 7 §"], '
    '"appeal": {"type": "appeal", "recipient": "FPA, PB 10, 00056 FPA", "period_days": 30}}'
)


def test_the_words_of_a_corpus_act_name_dont_make_a_text_swedish() -> None:
    assert not pii._is_swedish(SWEDISH_DECISION_JSON)
    assert not pii._is_swedish("Päätös perustuu lakiin: Lag om allmänt bostadsbidrag.")
    assert redact(SWEDISH_DECISION_JSON) == SWEDISH_DECISION_JSON


def test_a_json_key_is_never_a_name() -> None:
    # Owner, task 7.3b: the Swedish model tagged "amount" once the JSON held Swedish text.
    text = SWEDISH_DECISION_JSON[:-1] + (
        ', "note": "Jag vill överklaga beslutet eftersom min inkomst har ändrats och hyran är '
        'för hög.", "applicant": "Mikael Lindqvist"}'
    )
    assert pii._is_swedish(text)
    redacted = redact(text)
    for key in ("benefit", "period", "amount", "legal_basis", "appeal", "note", "applicant"):
        assert f'"{key}":' in redacted
    assert "Mikael" not in redacted
    assert "Lindqvist" not in redacted


@pytest.mark.parametrize(
    "text",
    [
        'Hakija "Mikael Lindqvist": hakemus saapui ja se on hyvä.',
        'Sökande "Mikael Lindqvist": ansökan kom in och den är bra.',
        '{"note": "Hakija \\"Mikael Lindqvist\\": hakemus saapui ja se on hyvä."}',
    ],
)
def test_a_quoted_name_before_a_colon_is_still_redacted(text: str) -> None:
    # Only a key after "{" or "," in the field names' shape counts (review, task 7.3b).
    redacted = redact(text)
    assert "Mikael" not in redacted
    assert "Lindqvist" not in redacted
