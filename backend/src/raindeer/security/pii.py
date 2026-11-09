"""PII redaction before model calls (ADR-0017).

Two levels:
- `redact_identifiers`: henkilötunnus, IBAN, Finnish phone numbers and email addresses, found by
  pattern and accepted only when their checksum passes. Runs before every intake model call.
- `redact`: the identifiers plus person names (spaCy NER through Presidio; Swedish text also
  through a Swedish pipeline) and street addresses. Postal code and municipality are kept. Its
  result, `RedactedText`, is the only text the `LlmClient` sends to an external alias that isn't
  approved.

Matches are replaced by typed placeholders. Nothing here logs the text.
"""

import re
from collections.abc import Callable, Iterator
from datetime import date
from enum import StrEnum
from functools import cache
from threading import Lock
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from presidio_analyzer import AnalyzerEngine
    from spacy.language import Language


class Placeholder(StrEnum):
    HETU = "[HETU]"
    IBAN = "[IBAN]"
    PHONE = "[PHONE]"
    EMAIL = "[EMAIL]"
    NAME = "[NAME]"
    ADDRESS = "[ADDRESS]"


_CONSTRUCTION_KEY = object()


class RedactedText(str):
    """Text that went through `redact`. Only `redact` makes one; any change to it (concatenation,
    formatting, slicing) gives back a plain `str`, which the client's egress guard refuses.
    `str.__new__(RedactedText, ...)` would get around the key; that only happens on purpose."""

    __slots__ = ()

    def __new__(cls, value: str, *, _key: object) -> Self:
        if _key is not _CONSTRUCTION_KEY:
            raise TypeError("RedactedText is made by raindeer.security.pii.redact only")
        return super().__new__(cls, value)


# --- henkilötunnus ---------------------------------------------------------------------------

_HETU = re.compile(r"(?<!\w)\d{6}[-+A-FU-Y]\d{3}[0-9A-Y](?![\w-])", re.IGNORECASE)
_HETU_PARTS = re.compile(r"(\d{2})(\d{2})(\d{2})([-+A-FU-Y])(\d{3})([0-9A-Y])")
_HETU_CHECK = "0123456789ABCDEFHJKLMNPRSTUVWXY"
# The 2023 reform added Y X W V U (1900s) and B C D E F (2000s) beside - and A.
_CENTURIES = {"+": 1800, **dict.fromkeys("-YXWVU", 1900), **dict.fromkeys("ABCDEF", 2000)}


def is_valid_hetu(value: str) -> bool:
    """A henkilötunnus with a real birth date and a matching mod-31 check character. Temporary
    and test individual numbers (900-999) count: they identify a person all the same."""
    match = _HETU_PARTS.fullmatch(value.upper())
    if match is None:
        return False
    day, month, year, sign, individual, check = match.groups()
    try:
        date(_CENTURIES[sign] + int(year), int(month), int(day))
    except ValueError:
        return False
    return _HETU_CHECK[int(day + month + year + individual) % 31] == check


# --- IBAN ------------------------------------------------------------------------------------

# Printed in groups of four or without spaces. The match may run into a following capitalised
# word ("… 0007 85 VIITE"), so shorter prefixes are tried too.
# Case-insensitive like the henkilötunnus: OCR may lower the letters.
_IBAN = re.compile(
    r"(?<![A-Za-z0-9])[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,4})?", re.IGNORECASE
)


def is_valid_iban(value: str) -> bool:
    """An IBAN of 15 to 34 characters whose check digits pass mod 97; spaces are ignored."""
    compact = value.replace(" ", "").upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", compact):
        return False
    rearranged = compact[4:] + compact[:4]
    return int("".join(str(int(char, 36)) for char in rearranged)) % 97 == 1


# --- phone numbers ---------------------------------------------------------------------------

# +358 or 00358, an optional "(0)", then the number in groups. Digits after the country code:
# 5 to 10.
_PHONE_INTERNATIONAL = re.compile(
    r"(?<![\w+])(?:\+|00)358[ -]?(?:\(0\)[ -]?)?\d{1,3}(?:[ -]?\d{2,4}){1,4}"
)
# A leading 0 with a 1-3 digit area or mobile code, optionally in brackets, then groups:
# 8 to 11 digits in all. Separators are a space or a hyphen; dots mean a date. Not after a digit
# and a dot or comma ("1.09", "720,00"), but after a word and one ("Puh.040…") it may start.
_PHONE_DOMESTIC = re.compile(r"(?<![\w+])(?<!\d[.,])(?:\(0\d{1,3}\)|0\d{1,3})(?:[ -]?\d{2,4}){1,4}")


def _is_international_phone(value: str) -> bool:
    digits = re.sub(r"\D", "", value.replace("(0)", ""))
    subscriber = digits.removeprefix("00").removeprefix("358")
    return 5 <= len(subscriber) <= 10


def _is_domestic_phone(value: str) -> bool:
    return 8 <= len(re.sub(r"\D", "", value)) <= 11


# --- email -----------------------------------------------------------------------------------

_EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}(?![\w-])")


# --- identifier redaction --------------------------------------------------------------------


def _prefixes(value: str) -> Iterator[str]:
    """`value`, then each shorter prefix that ends before a space or hyphen, longest first."""
    yield value
    for index in range(len(value) - 1, 0, -1):
        if value[index] in " -" and value[index - 1] not in " -":
            yield value[:index]


def _ends_cleanly(text: str, end: int) -> bool:
    """Not inside a word or a number: no letter or digit next, nor a separator and a digit."""
    rest = text[end : end + 2]
    return not rest[:1].isalnum() and not re.match(r"[-.,/]\d", rest)


def _replace_valid(
    text: str, pattern: re.Pattern[str], is_valid: Callable[[str], bool], placeholder: str
) -> str:
    """Replace the longest valid prefix of each match that ends cleanly. The search goes on right
    after the replaced part, so a second number in the rest of a match ("040 123 4567 050 765
    4321") is found too; after a match without a valid prefix it goes on one character later."""
    parts: list[str] = []
    copied = 0
    search_from = 0
    while match := pattern.search(text, search_from):
        accepted = next(
            (
                prefix
                for prefix in _prefixes(match.group(0))
                if _ends_cleanly(text, match.start() + len(prefix)) and is_valid(prefix)
            ),
            None,
        )
        if accepted is None:
            search_from = match.start() + 1
            continue
        parts += [text[copied : match.start()], placeholder]
        copied = search_from = match.start() + len(accepted)
    parts.append(text[copied:])
    return "".join(parts)


def _redact_phones(text: str) -> str:
    text = _replace_valid(text, _PHONE_INTERNATIONAL, _is_international_phone, Placeholder.PHONE)
    return _replace_valid(text, _PHONE_DOMESTIC, _is_domestic_phone, Placeholder.PHONE)


def redact_identifiers(text: str) -> str:
    """Replace every valid henkilötunnus, IBAN, Finnish phone number and email address.

    Emails go first (a local part may hold digits) and IBANs before phone numbers. Phone numbers
    are only looked for outside IBAN-shaped tokens: the groups of one that fails mod 97 look like
    phone groups, and a mod-97 failure stays as it is.
    """
    text = _EMAIL.sub(lambda _: Placeholder.EMAIL.value, text)
    text = _replace_valid(text, _HETU, is_valid_hetu, Placeholder.HETU)
    text = _replace_valid(text, _IBAN, is_valid_iban, Placeholder.IBAN)
    parts: list[str] = []
    last = 0
    for match in _IBAN.finditer(text):
        parts += [_redact_phones(text[last : match.start()]), match.group(0)]
        last = match.end()
    parts.append(_redact_phones(text[last:]))
    return "".join(parts)


# --- names and street addresses --------------------------------------------------------------


class RedactionModelMissingError(RuntimeError):
    """The Finnish spaCy model isn't installed in this environment."""


# fi_core_news_lg: the smallest Finnish pipeline that found every name in the hand-written
# samples (task 3.5; md missed first names after the surname). Installed from the spaCy model
# release wheel pinned in pyproject.toml.
_SPACY_MODEL = "fi_core_news_lg"
_LANGUAGE = "fi"
_PERSON = "PERSON"
_STREET_ADDRESS = "STREET_ADDRESS"

# Finnish and Swedish street name endings.
_STREET_SUFFIXES = [
    "tie",
    "katu",
    "kuja",
    "polku",
    "väylä",
    "kaari",
    "rinne",
    "piha",
    "raitti",
    "puisto",
    "tori",
    "aukio",
    "ranta",
    "mäki",
    "kumpu",
    "tanhua",
    "kaarre",
    "portti",
    "valli",
    "kierros",
    # Owner, task 7.3b: the synthetic Swedish decision's "Handelsesplanaden".
    "esplanadi",
    "esplanaden",
    "vägen",
    "gatan",
    "gränd",
    "stigen",
    "backen",
    "torget",
]
# Street name, house number (or range), staircase letter, apartment number ("as." optional).
# Spaces only, never a newline, so the postal code on the next line stays; the apartment number
# has at most three digits, so a postal code on the same line does too.
_STREET = (
    r"\b[A-ZÅÄÖ][a-zåäö]*(?:-[A-Za-zÅÄÖåäö][a-zåäö]*)*(?:"
    + "|".join(_STREET_SUFFIXES)
    + r") \d{1,4}(?:-\d{1,4})?(?: ?[A-Za-zÅÄÖ](?!\w))?"
    + r"(?: (?:as\. ?|bst\. ?|lgh )?\d{1,3}(?!\d))?"
)
# Not the placeholders: "[Hetu]" could read as a name.
_CAPITALISED_WORD = re.compile(r"(?<!\[)\b[A-ZÅÄÖ]{2,}\b(?!\])")
_NAME_WORD = r"[A-ZÅÄÖ][\wÅÄÖåäö-]*"
_NEXT_NAME_WORD = re.compile(" " + _NAME_WORD)
_PREVIOUS_NAME_WORD = re.compile(r"(?<!\S)" + _NAME_WORD + " $")
# How far back a preceding name word is looked for; longer than any name word.
_NAME_WORD_LOOKBACK = 64
# spaCy's labels other than PERSON; ignored, so Presidio doesn't warn that they are unmapped.
_IGNORED_LABELS = [
    "CARDINAL",
    "DATE",
    "EVENT",
    "FAC",
    "GPE",
    "LANGUAGE",
    "LAW",
    "LOC",
    "MONEY",
    "NORP",
    "ORDINAL",
    "ORG",
    "PERCENT",
    "PRODUCT",
    "QUANTITY",
    "TIME",
    "WORK_OF_ART",
]


@cache
def _analyzer() -> "AnalyzerEngine":
    """Presidio with only the spaCy PERSON recognizer and the street pattern. Built on first use,
    as loading the model takes about a second; the predefined recognizers stay off. Imported
    here, so importing this module (the LLM client does) doesn't load Presidio and spaCy."""
    import spacy.util
    from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer, RecognizerRegistry
    from presidio_analyzer.nlp_engine import NerModelConfiguration, SpacyNlpEngine
    from presidio_analyzer.predefined_recognizers import SpacyRecognizer

    # Presidio would download and pip-install a missing model at runtime.
    if not spacy.util.is_package(_SPACY_MODEL):
        raise RedactionModelMissingError(
            f"spaCy model {_SPACY_MODEL} is not installed; run uv sync (backend/pyproject.toml)"
        )
    nlp_engine = SpacyNlpEngine(
        models=[{"lang_code": _LANGUAGE, "model_name": _SPACY_MODEL}],
        ner_model_configuration=NerModelConfiguration(
            model_to_presidio_entity_mapping={_PERSON: _PERSON},
            labels_to_ignore=_IGNORED_LABELS,
        ),
    )
    registry = RecognizerRegistry(supported_languages=[_LANGUAGE])
    registry.add_recognizer(
        SpacyRecognizer(supported_language=_LANGUAGE, supported_entities=[_PERSON])
    )
    registry.add_recognizer(
        PatternRecognizer(
            supported_entity=_STREET_ADDRESS,
            supported_language=_LANGUAGE,
            patterns=[Pattern(name="finnish_street", regex=_STREET, score=0.9)],
            # Case matters: a street name starts with a capital.
            global_regex_flags=re.MULTILINE,
        )
    )
    return AnalyzerEngine(nlp_engine=nlp_engine, registry=registry, supported_languages=[_LANGUAGE])


def _title_case_capitals(text: str, pattern: re.Pattern[str] = _CAPITALISED_WORD) -> str:
    """ALL-CAPS words in title case, which the NER model needs ("VIRTANEN MATTI"). Same length,
    so the analysis offsets apply to the original."""
    return pattern.sub(lambda m: m.group(0)[0] + m.group(0)[1:].lower(), text)


# --- Swedish text (owner, task 7.3b; ADR-0017 amendment 2026-11-06) --------------------------

# On Swedish text the Finnish model takes ordinary words for names ("Ändring i", "byter bostad").
# sv_core_news_lg: md missed more persona names in the samples. Installed like the Finnish one.
_SWEDISH_MODEL = "sv_core_news_lg"
_SWEDISH_PERSON = "PRS"
_PROPER_NOUN_TAGS = frozenset({"PROPN", "X"})
# Function words that tell Swedish text from Finnish. Not "en" (Finnish "I don't"); a tie, or
# text with neither, stays Finnish as before.
_SWEDISH_WORDS = frozenset(
    {
        "och",
        "att",
        "som",
        "är",
        "för",
        "om",
        "ett",
        "inte",
        "jag",
        "det",
        "till",
        "av",
        "med",
        "på",
        "ska",
        "kan",
        "har",
        "vid",
        "den",
        "de",
        "dem",
        "vem",
        "vart",
        "hur",
        "när",
        "eller",
        "från",
        "hos",
        "efter",
        "också",
    }
)
_FINNISH_WORDS = frozenset(
    {
        "ja",
        "on",
        "että",
        "ei",
        "se",
        "tai",
        "kun",
        "jos",
        "mutta",
        "ovat",
        "olla",
        "voi",
        "minä",
        "mitä",
        "miten",
        "mikä",
        "kuka",
        "saa",
        "myös",
        "sekä",
        "vain",
        "eikä",
        "onko",
        "ole",
    }
)
# For the Swedish model only words of four capitals or more are title-cased: "Fpa" reads as a
# name, "FPA" doesn't.
_LONG_CAPITALISED_WORD = re.compile(r"(?<!\[)\b[A-ZÅÄÖ]{4,}\b(?!\])")
_WORD = re.compile(r"\w+")


def _is_swedish(text: str) -> bool:
    # An act's name says nothing of the text's language: Finnish text and the case file's JSON
    # cite "Lagen om allmänt bostadsbidrag" too.
    words = _WORD.findall(_act_names().sub(" ", text).lower())
    swedish = sum(word in _SWEDISH_WORDS for word in words)
    finnish = sum(word in _FINNISH_WORDS for word in words)
    return swedish > finnish


# `redact` runs in worker threads: two first Swedish texts would each load the model.
_SWEDISH_LOAD = Lock()
# A word tagged on its own needs only the tagger's components.
_NOT_FOR_TAGGING = ["parser", "lemmatizer", "ner"]


@cache
def _swedish_pipeline() -> "Language":
    import spacy
    import spacy.util

    if not spacy.util.is_package(_SWEDISH_MODEL):
        raise RedactionModelMissingError(
            f"spaCy model {_SWEDISH_MODEL} is not installed; run uv sync (backend/pyproject.toml)"
        )
    return spacy.load(_SWEDISH_MODEL)


def _loaded_swedish_pipeline() -> "Language":
    with _SWEDISH_LOAD:
        return _swedish_pipeline()


def _swedish_persons(text: str, finnish: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Name spans in Swedish text: the Swedish model's persons, and the Finnish model's where the
    Swedish tagger reads one of the words as a proper noun, in the sentence or on its own. Either
    model alone missed names of the personas the other found."""
    nlp = _loaded_swedish_pipeline()
    doc = nlp(_title_case_capitals(text, _LONG_CAPITALISED_WORD))

    def tagged_alone(word: str) -> str:
        return nlp(word, disable=_NOT_FOR_TAGGING)[0].pos_

    def has_proper_noun(start: int, end: int) -> bool:
        words = [t for t in doc if t.idx < end and t.idx + len(t) > start and t.is_alpha]
        return any(
            t.pos_ in _PROPER_NOUN_TAGS or tagged_alone(t.text) in _PROPER_NOUN_TAGS for t in words
        )

    swedish = [(ent.start_char, ent.end_char) for ent in doc.ents if ent.label_ == _SWEDISH_PERSON]
    return swedish + [(start, end) for start, end in finnish if has_proper_noun(start, end)]


def _with_adjacent_name_word(analysed: str, start: int, end: int) -> tuple[int, int]:
    """A one-word name widened by a capitalised word right next to it on the same line. The
    model often finds only one half of "Virtanen Matti", depending on the lines around it."""
    if any(char.isspace() for char in analysed[start:end]):
        return start, end
    if following := _NEXT_NAME_WORD.match(analysed, end):
        return start, following.end()
    if preceding := _PREVIOUS_NAME_WORD.search(
        analysed, max(0, start - _NAME_WORD_LOOKBACK), start
    ):
        return preceding.start(), end
    return start, end


# Company forms that end a company's name (owner, task 7.3). Tmi, Ay and Hb stay out: a sole
# trader's or partnership's name is often a person's. Matched on the analysed text, where "OY"
# reads "Oy"; an inflection follows a colon ("Oy:n").
_COMPANY_FORMS = ["Oy", "Oyj", "Ab", "Abp", "Ky", "Kb"]
_COMPANY_FORM = "(?:" + "|".join(_COMPANY_FORMS) + r")(?::\w+)?"
_ENDS_IN_COMPANY_FORM = re.compile(r"(?<!\S)" + _COMPANY_FORM + "$")
_FOLLOWED_BY_COMPANY_FORM = re.compile(" " + _COMPANY_FORM + r"(?![\w-])")
_LINE = re.compile(r"[^\r\n]+")
_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
# A JSON object key as the case file writes its field names (snake_case, every key in the
# recorded agent requests): after "{" or ",", so a quoted name before a colon in prose isn't one.
# Group 1 is the key.
_JSON_KEY = re.compile(r'[{,]\s*"([a-z_][a-z0-9_.]*)"\s*:')


def _json_key_ranges(text: str) -> list[tuple[int, int]]:
    return [key.span(1) for key in _JSON_KEY.finditer(text)]


@cache
def _act_names() -> re.Pattern[str]:
    """The corpus acts' names in the forms the reference parser reads, Finnish and Swedish.
    Imported here, so importing this module doesn't load the corpus package."""
    from raindeer.corpus.references import ACT_NAMES

    names = "|".join(ACT_NAMES.values())
    return re.compile(rf"(?<![\w-])(?:{names})(?![\w-])", re.IGNORECASE)


def _act_name_ranges(analysed: str) -> list[tuple[int, int]]:
    return [match.span() for match in _act_names().finditer(analysed)]


def _company_line_ranges(analysed: str, start: int, end: int) -> list[tuple[int, int]]:
    """The lines of a name span that end in a company form, or that a form follows."""
    ranges = []
    for line in _LINE.finditer(analysed, start, end):
        if _ENDS_IN_COMPANY_FORM.search(line.group(0)) or _FOLLOWED_BY_COMPANY_FORM.match(
            analysed, line.end()
        ):
            ranges.append(line.span())
    return ranges


def _name_parts(
    analysed: str, start: int, end: int, act_names: list[tuple[int, int]]
) -> list[tuple[int, int]]:
    """The parts of a name span to replace (ADR-0017 amendment 2026-11-02): the span less what
    lies within a corpus act's name or on a company's line. Each remaining line is trimmed to its
    letters and digits and dropped when it holds no letter. A span with nothing kept comes back
    whole, as before."""
    kept = [
        (max(start, kept_start), min(end, kept_end))
        for kept_start, kept_end in act_names + _company_line_ranges(analysed, start, end)
        if kept_start < end and kept_end > start
    ]
    if not kept:
        return [(start, end)]
    parts = []
    position = start
    for kept_start, kept_end in [*sorted(kept), (end, end)]:
        for line in _LINE.finditer(analysed, position, max(position, kept_start)):
            part_start, part_end = _trimmed(analysed, *line.span())
            if any(char.isalpha() for char in analysed[part_start:part_end]):
                parts.append((part_start, part_end))
        position = max(position, kept_end)
    return parts


def _trimmed(text: str, start: int, end: int) -> tuple[int, int]:
    while start < end and not text[start].isalnum():
        start += 1
    while end > start and not text[end - 1].isalnum():
        end -= 1
    return start, end


def _merged_spans(spans: list[tuple[int, int, str]]) -> list[tuple[int, int, str]]:
    """Overlapping spans joined; the joined span takes the placeholder of its longest part."""
    merged: list[tuple[int, int, str]] = []
    longest: list[int] = []
    for start, end, placeholder in sorted(spans):
        if merged and start < merged[-1][1]:
            last_start, last_end, last_placeholder = merged[-1]
            keep = placeholder if end - start > longest[-1] else last_placeholder
            merged[-1] = (last_start, max(end, last_end), keep)
            longest[-1] = max(longest[-1], end - start)
        else:
            merged.append((start, end, placeholder))
            longest.append(end - start)
    return merged


def redact(text: str) -> RedactedText:
    """Identifiers, person names and street addresses replaced; postal code and municipality
    kept. CPU-bound (spaCy): call it from a worker thread in async code."""
    text = redact_identifiers(text)
    analysed = _title_case_capitals(text)
    results = _analyzer().analyze(
        text=analysed, language=_LANGUAGE, entities=[_PERSON, _STREET_ADDRESS]
    )
    persons = [(r.start, r.end) for r in results if r.entity_type == _PERSON]
    if _is_swedish(text):
        persons = _swedish_persons(text, persons)
    act_names = _act_name_ranges(analysed)
    json_keys = _json_key_ranges(text)
    spans = [
        (r.start, r.end, Placeholder.ADDRESS.value) for r in results if r.entity_type != _PERSON
    ]
    for person_start, person_end in persons:
        # A date as the case file's JSON writes it is never a name (owner, task 7.12; ADR-0017
        # amendment 2026-11-05): the model tags some, "2026-09-01" among them.
        if _ISO_DATE.fullmatch(analysed, person_start, person_end):
            continue
        # Nor is a JSON key: the case file's field names, never user data (owner, task 7.3b;
        # ADR-0017 amendment 2026-11-06). The Swedish model tagged "amount".
        if any(
            key_start <= person_start and person_end <= key_end for key_start, key_end in json_keys
        ):
            continue
        start, end = _with_adjacent_name_word(analysed, person_start, person_end)
        spans += [
            (part_start, part_end, Placeholder.NAME.value)
            for part_start, part_end in _name_parts(analysed, start, end, act_names)
        ]
    for start, end, placeholder in reversed(_merged_spans(spans)):
        text = text[:start] + placeholder + text[end:]
    return RedactedText(text, _key=_CONSTRUCTION_KEY)
