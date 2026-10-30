"""Legal references in Finnish and Swedish texts (task 5.8, ADR-0021): a section's references to
sections, subsections, chapters and acts, and a decision's `legal_basis`. Pure: text in, targets
out.

A reference is a run of numbers labelled `§`, `momentti`/`mom.`, `kohta`/`punkten` or
`luku`/`kap.`, with lists ("6 ja 7 §", "7, 7 a och 9 c §") and ranges ("10-12 §", with an en
dash). The rules (owner review, task 5.8):
- The act: in Finnish the words right before the run name it ("hallintolain (434/2003) 50
  §:ssä"); in Swedish the words right after ("50 § i förvaltningslagen"), or right before when
  nothing follows and they carry a number or a corpus act's name (a decision's "Lagen om ...
  (938/2014) 7 §"). An act is a number in brackets, a Finlex `<ref>` at that place, a corpus act
  by name (`ACT_NAMES`), or a name the same wording gave a number earlier. "tämän lain",
  "edellä", "jäljempänä", "denna lag", "ovan", "nedan" and no act at all mean the citing act.
- "mainitun lain", "mainitun luvun", "mainitun pykälän", "den lagen", "i det kapitlet" and "den
  paragrafen" point to the latest act, chapter or section named before them in the wording.
- A chapter is dropped for a corpus act (none restarts its numbering per chapter) and kept as the
  key's prefix (`2:16`) for another act. Points are dropped; a subsection belongs to the last
  section before it.
- A range in the citing act covers its keys in document order (8 a in "7-9 §"); in another act it
  is expanded by number, with letters only at its ends.
- Not stored, only counted: the citing section itself ("1 momentissa", "i 2 mom."), a chapter of
  the citing act. Skipped: editorial notes ("on kumottu L:lla", "har upphävts genom L"). Another
  act alone, or its chapter, is a target without a section.
- What can't be resolved (an act named without a number, anaphora with nothing named before it,
  a bare section with no act in scope, a range that can't be expanded) is counted, never guessed.
"""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from functools import partial

from pydantic import PositiveInt

from raindeer.corpus.akn import ActRef
from raindeer.domain.base import DomainModel
from raindeer.domain.corpus import Language, SectionKey, StatuteId


class RefTarget(DomainModel):
    statute_id: StatuteId
    section_key: SectionKey | None = None
    subsection: PositiveInt | None = None


class ResolvedKind(StrEnum):
    SECTION = "section"  # a section or subsection of an act: stored
    ACT = "act"  # another act alone or its chapter: stored without a section
    OWN_SECTION = "own_section"  # the citing section itself: counted
    OWN_CHAPTER = "own_chapter"  # a chapter of the citing act: counted


class Unresolved(StrEnum):
    NAMED_ACT = "named_act"  # named without a number; not a corpus act, nor numbered earlier
    ANAPHORA = "anaphora"  # "mainitun lain" with nothing named before it
    NO_ACT = "no_act"  # a bare section with no act in scope (a `legal_basis` string)
    RANGE = "range"  # a range whose ends can't be expanded
    # A section the citing act doesn't have: its act is likely named where the parser doesn't
    # look ("35 § och 36 § ... och 76 a § i barnskyddslagen").
    NO_SECTION = "no_section"


class UnresolvedRef(DomainModel):
    kind: Unresolved
    text: str


class ParsedReferences(DomainModel):
    """Targets once each, in order of appearance; counts per reference (one run of numbers, an
    act alone or a section anaphora)."""

    targets: tuple[RefTarget, ...] = ()
    resolved: Mapping[ResolvedKind, int] = {}
    unresolved: tuple[UnresolvedRef, ...] = ()


# --- Act names -----------------------------------------------------------------------------------


def _titled_fin(title: str) -> str:
    """A Finnish title as a decision writes it ("laki X") or as a statute cites it ("X annetun
    lain")."""
    words = r"\s+".join(title.split())
    return rf"(?:laki\s+{words}|{words}\s+annetu(?:n|ssa|sta|lla)\s+la(?:in|issa|kia|kiin))"


def _titled_swe(title: str) -> str:
    return r"lag(?:en)?\s+" + r"\s+".join(title.split())


_LAW_FORMS = r"(?:ki|in|issa|kia|kiin)"

# The corpus acts' names in the forms statutes and decisions use; the registry's titles
# (`corpus/statutes.py`) in Finnish genitive, inessive, partitive and illative, and Swedish with
# and without the article.
ACT_NAMES: Mapping[tuple[StatuteId, Language], str] = {
    ("434/2003", Language.FIN): rf"hallintola{_LAW_FORMS}",
    ("434/2003", Language.SWE): r"förvaltningslag(?:en)?",
    ("938/2014", Language.FIN): _titled_fin("yleisestä asumistuesta"),
    ("938/2014", Language.SWE): _titled_swe("om allmänt bostadsbidrag"),
    ("1412/1997", Language.FIN): _titled_fin("toimeentulotuesta"),
    ("1412/1997", Language.SWE): _titled_swe("om utkomststöd"),
    ("48/2026", Language.FIN): rf"yleistukila{_LAW_FORMS}",
    ("48/2026", Language.SWE): _titled_swe("om allmänt stöd"),
    ("150/1930", Language.FIN): _titled_fin("säädettyjen määräaikain laskemisesta"),
    ("150/1930", Language.SWE): _titled_swe("om beräknande av laga tid"),
    # 731/2001 § 20 a writes "viranomaistoiminnasta".
    ("13/2003", Language.FIN): _titled_fin("sähköisestä asioinnista viranomaistoiminna(?:ssa|sta)"),
    ("13/2003", Language.SWE): _titled_swe(
        "om elektronisk kommunikation i myndigheternas verksamhet"
    ),
    ("731/2001", Language.FIN): _titled_fin("kansaneläkelaitoksesta"),
    ("731/2001", Language.SWE): _titled_swe("om folkpensionsanstalten"),
}
CORPUS_ACTS = frozenset(statute_id for statute_id, _ in ACT_NAMES)

_ALIASES: Mapping[Language, tuple[tuple[StatuteId, str], ...]] = {
    language: tuple(
        (s, rf"(?<![\w-])(?:{p})(?![\w-])")
        for (s, lang), p in ACT_NAMES.items()
        if lang is language
    )
    for language in Language
}

# --- Patterns ------------------------------------------------------------------------------------

_FLAGS = re.IGNORECASE | re.VERBOSE
_SEPARATORS = r"(?:ja|tai|taikka|sekä|och|eller|samt)\b"
# Finlex writes ranges with an en dash, an em dash or a hyphen.
_DASHES = "\u2013\u2014-"
# One token of a run, after optional whitespace. A number's letters (`8 a`) are taken only before
# another token, so "6 ja 7 §" isn't read as section `6ja`.
_TOKEN = re.compile(
    rf"""\s*(?:
      (?P<num>\d{{1,3}}(?![\d/]|\.\d)(?:\s?[a-z]{{1,2}}(?=\s*(?:§|[{_DASHES}]|,|{_SEPARATORS}|luvu|luku|kap)))?)
    | (?P<dash>[{_DASHES}])
    | (?P<sep>,|{_SEPARATORS})
    | (?P<sect>§(?::[a-zäö]+)?)
    | (?P<sub>moment\w*|mom\b\.?)
    | (?P<point>koh[td]\w*|punkt\w*)
    | (?P<chap>lu(?:ku|vu(?:n|t|ssa|sta|issa|lla|ksi))\b|kap\b\.?|kapitl\w*)
    )""",
    _FLAGS,
)
# At most three digits: "vuonna 2015, 7 §:n" starts at 7.
_RUN_START = re.compile(r"(?<![\w./:(])\d{1,3}(?!\d)")
_NUMBER = re.compile(r"(\d+)\s?([a-z]{0,2})", re.IGNORECASE)
_STATUTE = r"\(\s*(?P<number>\d+)\s*/\s*(?P<year>\d{4})\s*\)"
_STATUTE_MENTION = re.compile(_STATUTE)
# Editorial notes in the consolidated text: a repeal or a temporary wording, with its amending act.
_NOTE_LINE = re.compile(r"\bL:lla\b|\bgenom L\b")
# "kumotaan ... 5 ja 6 §, sellaisina kuin niistä ovat 5 § asetuksessa 461/1962 ...;": which acts
# amended the repealed sections, not references.
_AMENDMENT_LIST = re.compile(
    r"sellais(?:ina|ena)\s+kuin\s+(?:ne|niistä|se|siitä)\b[^;\n]*?(?:;|\.(?=\s|$)|$)"
    r"|\bav\s+dessa\b(?=[^\n]*\bsådana?\s+den?\s+lyder)[^\n]*",
    re.IGNORECASE,
)
# The amending act a note cites as a Finlex `<ref>` ("9.12.2016/1107"): not a reference.
_AMENDING_ACT = re.compile(r"^\d{1,2}\.\d{1,2}\.\d{4}/\d+$")

_NAME_FIN = r"""(?:
    (?:[\w-]+\s+){0,2}?[\w-]+\s+annetu(?:n|ssa|sta|lla)\s+la(?:in|issa|kia|kiin)
  | \blaki(?:\s+[\w-]+){1,4}?
  | (?<![\w-])[\w-]*(?:la(?:in|issa|kia|kiin|ki)|kaar(?:en|essa|i)
                      |asetukse(?:n|ssa)|asetusta|asetus)
)"""
_SWE_LAW_OF = r"lag(?:en)?\s+(?:om|angående)\s+"
# "förslagen", "avslagen", "underlagen" end like a law's name.
_SWE_COMPOUND = (
    r"(?<![\w-])(?!(?:förslagen|avslagen|underlagen|utslagen|anslagen|beslagen)\b)"
    r"[\w-]*(?:lagen|balken|förordningen)"
)
_NAME_SWE = rf"(?:{_SWE_LAW_OF}[^()§\d\n,.;:]+?|{_SWE_COMPOUND})"
# A name without a number runs to the punctuation, or to the verb or conjunction after it.
_SWE_NAME_ENDS = r"\s(?:som|och|eller|samt|ska|skall|är|inte|har|kan|tillämpas)\b"
_NAME_SWE_GREEDY = rf"(?:{_SWE_LAW_OF}(?:(?!{_SWE_NAME_ENDS})[^()§\d\n,.;:])+|{_SWE_COMPOUND})"

_FIN_SAME = (
    r"(?:tämän\s+lain|tässä\s+laissa|tätä\s+lakia|(?:edellä|jäljempänä)(?:\s+mainitu\w*)?|ylempänä)"
)
_FIN_ACT_ANAPHORA = (
    r"(?:(?:viimeksi\s+)?(?:mainitun|sanotun|saman)\s+lain"
    r"|(?:mainitussa|sanotussa|samassa)\s+laissa)"
)
_FIN_CHAPTER_ANAPHORA = r"(?:(?:viimeksi\s+)?(?:mainitun|sanotun|saman)\s+luvun)"
_FIN_SECTION_ANAPHORA = r"(?:(?:mainitu|sanotu|sama)(?:n|ssa)\s+pykälä(?:n|ssä))"
_SWE_SAME = r"(?:denna\s+lag|den\s+här\s+lagen|ovan|nedan)\b"
_SWE_ACT_ANAPHORA = r"(?:den|samma|nämnda|sistnämnda|förstnämnda)\s+lag(?:en)?\b"
_SWE_CHAPTER_ANAPHORA = r"(?:det|samma|nämnda)\s+kapitlet\b"
_SWE_SECTION_ANAPHORA = r"(?:den|samma|nämnda)\s+paragrafen\b"

_SECTION_ANAPHORA = {
    Language.FIN: re.compile(_FIN_SECTION_ANAPHORA, re.IGNORECASE),
    Language.SWE: re.compile(_SWE_SECTION_ANAPHORA, re.IGNORECASE),
}


def _ending(pattern: str) -> re.Pattern[str]:
    """`pattern` right before the end of a text, whitespace allowed."""
    return re.compile(rf"(?:{pattern})\s*$", _FLAGS)


def _starting(pattern: str) -> re.Pattern[str]:
    """`pattern` at the start of a text, after whitespace and "i"."""
    return re.compile(rf"^\s*(?:i\s+)?(?:{pattern})", _FLAGS)


# --- Ranges --------------------------------------------------------------------------------------

_RANGE_LIMIT = 100


def _split_key(key: str) -> tuple[int, str]:
    match = _NUMBER.fullmatch(key)
    if match is None:
        raise ValueError(f"not a section number: {key!r}")
    return int(match[1]), match[2].lower()


def _letters(number: int, first: str, last: str) -> list[str] | None:
    """`7a`..`7c`; `first` "" starts at the bare number. Single letters only."""
    if len(first) > 1 or len(last) > 1:
        return None
    start = ord(first) if first else ord("a") - 1
    if ord(last) < start:
        return None
    return ([] if first else [str(number)]) + [
        f"{number}{chr(c)}" for c in range(max(start, ord("a")), ord(last) + 1)
    ]


def expand_range(start: str, end: str, order: Sequence[str] = ()) -> list[str] | None:
    """The keys from `start` to `end`: by `order` (the citing act's keys in document order) when
    it holds both ends, else by number with letters only at the ends. None when it can't be
    expanded (reversed, too long, two-letter ends)."""
    if start in order and end in order:
        first, last = order.index(start), order.index(end)
        return list(order[first : last + 1]) if first <= last else None
    (n1, l1), (n2, l2) = _split_key(start), _split_key(end)
    if n1 == n2:
        return _letters(n1, l1, l2) if l2 else ([start] if start == end else None)
    if n1 > n2 or n2 - n1 > _RANGE_LIMIT or len(l1) > 1 or len(l2) > 1:
        return None
    middle = [str(n) for n in range(n1 + 1, n2)]
    tail = _letters(n2, "", l2) if l2 else [str(n2)]
    return [start, *middle, *(tail or [])]


# --- Runs ----------------------------------------------------------------------------------------

type _Spec = tuple[str, str | None]  # a key, or a range's two ends


@dataclass
class _Item:
    chapter: str | None
    section: _Spec | None  # None: the chapter alone
    subsection: int | None = None


@dataclass
class _Run:
    start: int
    end: int
    items: list[_Item] = field(default_factory=list)
    # Subsections or points with no section before them in the run: the citing section's own,
    # unless a section anaphora names another.
    own_subsections: list[int] = field(default_factory=list)
    own: bool = False


def _key(token: str) -> str:
    number, letters = _split_key(token)
    return f"{number}{letters}"


def _numbers(specs: Sequence[_Spec]) -> list[int]:
    """Subsection numbers of a list with ranges ("1-3 momentissa")."""
    found: list[int] = []
    for first, last in specs:
        if not first.isdigit() or (last is not None and not last.isdigit()):
            continue
        found.extend(range(int(first), int(last or first) + 1))
    return found


def _read_run(text: str, start: int) -> _Run | None:
    """The run of numbers and labels at `start`, or None when no label follows the numbers."""
    tokens: list[tuple[str, str, int]] = []
    position = start
    while (match := _TOKEN.match(text, position)) is not None and match.lastgroup is not None:
        tokens.append((match.lastgroup, match[match.lastgroup], match.end()))
        position = match.end()
    labelled = [
        i for i, (kind, _, _) in enumerate(tokens) if kind in {"sect", "sub", "point", "chap"}
    ]
    if not labelled:
        return None
    tokens = tokens[: labelled[-1] + 1]
    run = _Run(start=start, end=tokens[-1][2])
    pending: list[_Spec] = []
    chapters: list[_Spec] | None = None
    chapter: str | None = None
    last: _Item | None = None
    ranged = False
    for kind, value, _ in tokens:
        if kind == "num":
            if ranged and pending:
                pending[-1] = (pending[-1][0], _key(value))
            else:
                pending.append((_key(value), None))
            ranged = False
        elif kind == "dash":
            ranged = True
        elif kind == "sep":
            ranged = False
        elif kind == "chap":
            if chapters:
                run.items.extend(_Item(c, None) for c, _ in chapters)
            chapters, pending, last = pending, [], None
        elif kind == "sect":
            if chapters is not None:
                if len(chapters) == 1 and chapters[0][1] is None:
                    chapter = chapters[0][0]
                else:
                    run.items.extend(_Item(c, None) for c, _ in chapters)
                    chapter = None
                chapters = None
            items = [_Item(chapter, spec) for spec in pending]
            run.items.extend(items)
            last = items[-1] if items else last
            pending = []
        elif kind == "sub":
            subsections = _numbers(pending)
            pending = []
            # "7 §:n momentissa" has no number: the section stays whole.
            if (
                subsections
                and last is not None
                and last.section is not None
                and last.section[1] is None
            ):
                index = next(i for i, item in enumerate(run.items) if item is last)
                run.items[index : index + 1] = [
                    _Item(last.chapter, last.section, s) for s in subsections
                ]
            elif subsections and last is None:
                run.own_subsections.extend(subsections)
                run.own = True
            last = None
        elif kind == "point":
            pending = []
            if not run.items and not run.own_subsections:
                run.own = True
    if chapters:
        run.items.extend(_Item(c, None) for c, _ in chapters)
    return run


# --- Act phrases ---------------------------------------------------------------------------------


class _Phrase(StrEnum):
    NONE = "none"
    SAME = "same"
    ACT = "act"  # a number, a corpus act's name or a `<ref>`
    NAMED = "named"  # a name only; a number the wording gave it earlier may resolve it
    ACT_ANAPHORA = "act_anaphora"
    CHAPTER_ANAPHORA = "chapter_anaphora"
    SECTION_ANAPHORA = "section_anaphora"
    # A bare Finnish run later in the sentence of another run, or an item of a list whose
    # introduction ends in a run ("työttömyysturvalain 2 luvun:"): that run's act and chapter.
    CONTINUES = "continues"


@dataclass(frozen=True)
class _Act:
    phrase: _Phrase
    start: int
    end: int
    statute_id: StatuteId | None = None
    name: str | None = None
    # The short name "(703/2023), jäljempänä asiakastietolaki," gives the act.
    short: str | None = None
    # CONTINUES: the start of the run whose act and chapter this one takes.
    source: int | None = None


type _Anchors = Sequence[tuple[int, int, StatuteId]]


def _statute(match: re.Match[str]) -> StatuteId:
    return f"{int(match['number'])}/{match['year']}"


def _name_key(name: str, language: Language) -> str | None:
    """A name as remembered within one wording: Finnish without its case ending, Swedish without
    the article. None for a bare "lain" or "lagen", which names nothing."""
    words = name.lower().split()
    if language is Language.SWE:
        key = re.sub(r"^lagen\b", "lag", " ".join(words))
        return None if key == "lag" else key
    annetu = [i for i, word in enumerate(words) if word.startswith("annetu")]
    if annetu:
        return f"{words[annetu[0] - 1]} annetu" if annetu[0] > 0 else None
    if words[0] == "laki":
        return " ".join(words[1:]) or None
    stem = re.sub(
        r"(la|kaar|asetu)(?:ki|in|issa|kia|kiin|en|essa|i|ksen|ksessa|sta|s)$", r"\1", words[-1]
    )
    return None if stem == "la" else stem


def _alias(
    text: str, language: Language, *, at_end: bool
) -> tuple[StatuteId, re.Match[str]] | None:
    for statute_id, pattern in _ALIASES[language]:
        match = (_ending(pattern) if at_end else _starting(pattern)).search(text)
        if match is not None:
            return statute_id, match
    return None


def _anchor_at(anchors: _Anchors, start: int, end: int) -> StatuteId | None:
    for first, last, statute_id in anchors:
        if first < end and start < last:
            return statute_id
    return None


_FIN_BEFORE: tuple[tuple[_Phrase, re.Pattern[str]], ...] = (
    (_Phrase.ACT_ANAPHORA, _ending(_FIN_ACT_ANAPHORA)),
    (_Phrase.CHAPTER_ANAPHORA, _ending(_FIN_CHAPTER_ANAPHORA)),
    (_Phrase.SECTION_ANAPHORA, _ending(_FIN_SECTION_ANAPHORA)),
    (_Phrase.SAME, _ending(_FIN_SAME)),
)
_SWE_AFTER: tuple[tuple[_Phrase, re.Pattern[str]], ...] = (
    (_Phrase.SAME, _starting(_SWE_SAME)),
    (_Phrase.ACT_ANAPHORA, _starting(_SWE_ACT_ANAPHORA)),
    (_Phrase.CHAPTER_ANAPHORA, _starting(_SWE_CHAPTER_ANAPHORA)),
    (_Phrase.SECTION_ANAPHORA, _starting(_SWE_SECTION_ANAPHORA)),
)
_WITH_NUMBER = {
    Language.FIN: _ending(
        rf"(?:(?P<name>{_NAME_FIN})\s*)?{_STATUTE}(?:\s*,\s*jäljempänä\s+(?P<short>[\w-]+)\s*,)?"
    ),
    Language.SWE: _ending(rf"(?:(?P<name>{_NAME_SWE})\s*)?{_STATUTE}"),
}
_SWE_AFTER_NUMBER = _starting(rf"(?:(?P<name>{_NAME_SWE})\s*)?{_STATUTE}")
_FIN_NAME = _ending(rf"(?P<name>{_NAME_FIN})")
_SWE_NAME = _starting(rf"(?P<name>{_NAME_SWE_GREEDY})")
# An act named anywhere, for acts named alone ("säädetään hallintolaissa").
_ANY_NAME = {
    Language.FIN: re.compile(rf"(?:{_NAME_FIN})(?![\w-])", _FLAGS),
    Language.SWE: re.compile(_NAME_SWE_GREEDY, _FLAGS),
}
# A name's number right after it, or after a Swedish date ("förordningen av den 1 november 1963").
_NUMBER_FOLLOWS = re.compile(rf"(?:\s+av\s+den\s+\d{{1,2}}\s+\w+\s+\d{{4}})?\s*{_STATUTE}")
# Words that make a name the citing act or an anaphora, not an act named alone.
_NOT_A_NAME_BEFORE = re.compile(
    r"(?:tämän|tässä|tätä|mainitun|mainitussa|sanotun|sanotussa|saman|samassa|"
    r"den|denna|samma|nämnda|sistnämnda|förstnämnda)\s*$",
    re.IGNORECASE,
)

_WINDOW = 200
_SHORT_NAME = re.compile(r"\s*,\s*jäljempänä\s+(?P<short>[\w-]+)\s*,", re.IGNORECASE)
_LIST_ITEM = re.compile(r"\s*\d{1,3}\s?[a-z]?\)\s*$")
_SENTENCE_END = re.compile(r"[.;](?:\s|$)|\n")


def _before(
    text: str, run: _Run, language: Language, anchors: _Anchors, *, names: bool
) -> _Act | None:
    """The act phrase that ends right before the run."""
    offset = max(0, run.start - _WINDOW)
    window = text[offset : run.start]
    if language is Language.FIN:
        for phrase, pattern in _FIN_BEFORE:
            if (match := pattern.search(window)) is not None:
                return _Act(phrase, offset + match.start(), run.start)
    if (match := _WITH_NUMBER[language].search(window)) is not None:
        return _Act(
            _Phrase.ACT,
            offset + match.start(),
            run.start,
            _statute(match),
            match["name"],
            match.groupdict().get("short"),
        )
    if (alias := _alias(window, language, at_end=True)) is not None:
        return _Act(_Phrase.ACT, offset + alias[1].start(), run.start, alias[0])
    if names and (match := _FIN_NAME.search(window)) is not None:
        return _named(match["name"], offset + match.start(), run.start, anchors)
    return None


def _after(text: str, run: _Run, anchors: _Anchors) -> _Act | None:
    """The Swedish act phrase that starts right after the run."""
    window = text[run.end : run.end + _WINDOW]
    for phrase, pattern in _SWE_AFTER:
        if (match := pattern.search(window)) is not None:
            return _Act(phrase, run.end, run.end + match.end())
    if (match := _SWE_AFTER_NUMBER.search(window)) is not None:
        return _Act(_Phrase.ACT, run.end, run.end + match.end(), _statute(match), match["name"])
    if (alias := _alias(window, Language.SWE, at_end=False)) is not None:
        return _Act(_Phrase.ACT, run.end, run.end + alias[1].end(), alias[0])
    if (match := _SWE_NAME.search(window)) is not None:
        return _named(match["name"], run.end, run.end + match.end(), anchors)
    return None


def _named(name: str, start: int, end: int, anchors: _Anchors) -> _Act:
    statute_id = _anchor_at(anchors, start, end)
    if statute_id is not None:
        return _Act(_Phrase.ACT, start, end, statute_id)
    return _Act(_Phrase.NAMED, start, end, name=name)


def _act_of(text: str, run: _Run, language: Language, anchors: _Anchors) -> _Act:
    """The run's act phrase; it depends on the text only, so it is read before any resolving."""
    if language is Language.FIN:
        found = _before(text, run, language, anchors, names=True)
    else:
        found = _after(text, run, anchors) or _before(text, run, language, anchors, names=False)
    return found or _Act(_Phrase.NONE, run.start, run.start)


# --- Resolution ----------------------------------------------------------------------------------


@dataclass
class _Wording:
    """One parse's state: the citing act and what the wording has named so far."""

    language: Language
    statute_id: StatuteId | None
    section_key: SectionKey | None
    order: Sequence[str]
    names: dict[str, StatuteId] = field(default_factory=dict)
    # The latest act named; None with `last_unknown` when it was named without a known number.
    last_act: StatuteId | None = None
    last_unknown: bool = False
    last_chapter: tuple[StatuteId, str] | None = None
    last_section: tuple[StatuteId, str] | None = None
    # Each run's act and chapter by its start, or why it wasn't resolved.
    outcomes: dict[int, tuple[StatuteId, str | None] | Unresolved] = field(default_factory=dict)
    targets: list[RefTarget] = field(default_factory=list)
    resolved: dict[ResolvedKind, int] = field(default_factory=dict)
    unresolved: list[UnresolvedRef] = field(default_factory=list)

    def count(self, kind: ResolvedKind) -> None:
        self.resolved[kind] = self.resolved.get(kind, 0) + 1

    def fail(self, kind: Unresolved, text: str) -> None:
        # Nothing named before an unresolved reference is an antecedent after it.
        self.last_chapter = self.last_section = None
        self.unresolved.append(UnresolvedRef(kind=kind, text=" ".join(text.split())))

    def remember(self, name: str | None, statute_id: StatuteId) -> None:
        key = _name_key(name, self.language) if name else None
        if key is not None:
            self.names[key] = statute_id

    def recall(self, name: str) -> StatuteId | None:
        key = _name_key(name, self.language)
        if key is None:
            return None
        if self.language is Language.SWE:
            # A Swedish name read without its number ends at the next punctuation, verb or
            # conjunction, so it may run past the remembered name or stop inside it.
            return next(
                (
                    s
                    for known, s in self.names.items()
                    if key.startswith(known) or known.startswith(key)
                ),
                None,
            )
        return self.names.get(key)

    def mention(self, statute_id: StatuteId | None) -> None:
        self.last_act, self.last_unknown = statute_id, statute_id is None


def _run_act(
    act: _Act, wording: _Wording, shown: str
) -> tuple[StatuteId, str | None, str | None] | None:
    """The run's act, and the chapter or section an anaphora names; None when unresolved."""
    match act.phrase:
        case _Phrase.ACT | _Phrase.NAMED:
            statute_id = act.statute_id or (wording.recall(act.name) if act.name else None)
            if statute_id is None:
                wording.mention(None)
                wording.fail(Unresolved.NAMED_ACT, shown)
                return None
            if act.phrase is _Phrase.ACT:
                wording.remember(act.name, statute_id)
                wording.remember(act.short, statute_id)
            if statute_id != wording.statute_id:
                wording.mention(statute_id)
            return statute_id, None, None
        case _Phrase.ACT_ANAPHORA:
            if wording.last_act is None or wording.last_unknown:
                wording.fail(Unresolved.ANAPHORA, shown)
                return None
            return wording.last_act, None, None
        case _Phrase.CHAPTER_ANAPHORA | _Phrase.SECTION_ANAPHORA:
            last = (
                wording.last_chapter
                if act.phrase is _Phrase.CHAPTER_ANAPHORA
                else wording.last_section
            )
            if last is None:
                wording.fail(Unresolved.ANAPHORA, shown)
                return None
            if act.phrase is _Phrase.CHAPTER_ANAPHORA:
                return last[0], last[1], None
            return last[0], None, last[1]
        case _Phrase.CONTINUES if act.source in wording.outcomes:
            source = wording.outcomes[act.source]
            if isinstance(source, Unresolved):
                wording.fail(source, shown)
                return None
            return source[0], source[1], None
        case _:
            if wording.statute_id is None:
                wording.fail(Unresolved.NO_ACT, shown)
                return None
            return wording.statute_id, None, None


def _resolve_run(text: str, run: _Run, act: _Act, wording: _Wording) -> None:
    """Targets and counts of one run with its act phrase; updates what the wording named."""
    shown = text[min(act.start, run.start) : max(act.end, run.end)]
    found = _run_act(act, wording, shown)
    if found is None:
        wording.outcomes[run.start] = wording.unresolved[-1].kind
        return
    statute_id, chapter_hint, section_hint = found
    wording.outcomes[run.start] = (statute_id, chapter_hint)
    own_act = statute_id == wording.statute_id
    targets: list[RefTarget] = []
    kinds: set[ResolvedKind] = set()
    for item in run.items:
        chapter = item.chapter or chapter_hint
        if chapter is not None:
            wording.last_chapter = (statute_id, chapter)
            wording.outcomes[run.start] = (statute_id, chapter)
        if item.section is None:
            if own_act:
                kinds.add(ResolvedKind.OWN_CHAPTER)
            else:
                targets.append(RefTarget(statute_id=statute_id))
                kinds.add(ResolvedKind.ACT)
            continue
        first, last = item.section
        keys = (
            [first] if last is None else expand_range(first, last, wording.order if own_act else ())
        )
        if keys is None:
            wording.unresolved.append(
                UnresolvedRef(kind=Unresolved.RANGE, text=" ".join(shown.split()))
            )
            continue
        for key in keys:
            if chapter is not None and statute_id not in CORPUS_ACTS:
                key = f"{chapter}:{key}"
            if own_act and wording.order and key not in wording.order:
                wording.fail(Unresolved.NO_SECTION, shown)
                continue
            wording.last_section = (statute_id, key)
            if own_act and key == wording.section_key:
                kinds.add(ResolvedKind.OWN_SECTION)
                continue
            targets.append(
                RefTarget(statute_id=statute_id, section_key=key, subsection=item.subsection)
            )
            kinds.add(ResolvedKind.SECTION)
    if run.own and section_hint is not None:
        subsections: list[int | None] = list(run.own_subsections) or [None]
        targets.extend(
            RefTarget(statute_id=statute_id, section_key=section_hint, subsection=s)
            for s in subsections
        )
        kinds.add(ResolvedKind.SECTION)
    elif run.own:
        kinds.add(ResolvedKind.OWN_SECTION)
    wording.targets.extend(targets)
    # A run counts once, as the first of these it holds.
    for kind in ResolvedKind:
        if kind in kinds:
            wording.count(kind)
            break


def _resolve_mention(
    text: str, start: int, end: int, statute_id: StatuteId, wording: _Wording
) -> None:
    """An act named alone ("sosiaalihuoltolain (1301/2014) mukaan"): a target without a section."""
    named = _WITH_NUMBER[wording.language].search(text[max(0, start - _WINDOW) : end])
    wording.remember(named["name"] if named else None, statute_id)
    if (short := _SHORT_NAME.match(text, end)) is not None:
        wording.remember(short["short"], statute_id)
    if statute_id == wording.statute_id:
        return
    wording.mention(statute_id)
    wording.targets.append(RefTarget(statute_id=statute_id))
    wording.count(ResolvedKind.ACT)


def _named_alone(text: str, language: Language, anchors: _Anchors) -> list[_Act]:
    """Acts named without a run of numbers: a corpus act by name, a `<ref>`, or a name only.
    A name followed by its number is left to the number's mention."""
    found: list[_Act] = []
    for match in _ANY_NAME[language].finditer(text):
        name = match[0]
        if _name_key(name, language) is None or _NOT_A_NAME_BEFORE.search(text[: match.start()]):
            continue
        if _NUMBER_FOLLOWS.match(text, match.end()) is not None:
            continue
        alias = _alias(name, language, at_end=True) or _alias(name, language, at_end=False)
        if alias is not None:
            found.append(_Act(_Phrase.ACT, match.start(), match.end(), alias[0]))
        else:
            found.append(_named(name, match.start(), match.end(), anchors))
    return found


def _resolve_named(act: _Act, wording: _Wording) -> None:
    """An act named alone: a target without a section, and the antecedent of "mainitun lain".
    A name with no known number isn't counted (the name patterns also match words like
    "sellain"), but no earlier act stays the antecedent."""
    statute_id = act.statute_id or (wording.recall(act.name) if act.name else None)
    if statute_id is None:
        wording.mention(None)
        return
    if statute_id == wording.statute_id:
        return
    wording.mention(statute_id)
    wording.targets.append(RefTarget(statute_id=statute_id))
    wording.count(ResolvedKind.ACT)


def _resolve_anaphora(text: str, start: int, end: int, wording: _Wording) -> None:
    """A section named by anaphora alone ("som avses i den paragrafen")."""
    if wording.last_section is None:
        wording.fail(Unresolved.ANAPHORA, text[start:end])
        return
    statute_id, key = wording.last_section
    if statute_id == wording.statute_id and key == wording.section_key:
        wording.count(ResolvedKind.OWN_SECTION)
        return
    wording.targets.append(RefTarget(statute_id=statute_id, section_key=key))
    wording.count(ResolvedKind.SECTION)


def _blank_notes(text: str) -> str:
    """Editorial note lines and the amendment lists of repeal provisions replaced by spaces, so
    positions stay those of the text."""
    text = "\n".join(
        " " * len(line) if _NOTE_LINE.search(line) else line for line in text.split("\n")
    )
    return _AMENDMENT_LIST.sub(lambda match: " " * len(match[0]), text)


def _place_anchors(text: str, anchors: list[ActRef]) -> list[tuple[int, int, StatuteId]]:
    """Where this subsection shows the wording's `<ref>`s, in order; placed ones are removed."""
    placed: list[tuple[int, int, StatuteId]] = []
    cursor = 0
    for anchor in list(anchors):
        found = text.find(anchor.text, cursor) if anchor.text else -1
        if found < 0:
            continue
        placed.append((found, found + len(anchor.text), anchor.statute_id))
        cursor = found + len(anchor.text)
        anchors.remove(anchor)
    return placed


def _runs(text: str) -> list[_Run]:
    runs: list[_Run] = []
    position = 0
    while (start := _RUN_START.search(text, position)) is not None:
        run = _read_run(text, start.start())
        if run is None:
            position = start.end()
            continue
        runs.append(run)
        position = run.end
    return runs


def _overlaps(spans: Sequence[tuple[int, int]], start: int, end: int) -> bool:
    return any(first < end and start < last for first, last in spans)


def _list_introduction(text: str, run: _Run, acted: Sequence[tuple[_Run, _Act]]) -> _Run | None:
    """For the first run of a list item ("1) 1 §:ssä"), the run that ends the list's
    introduction right before its colon ("työttömyysturvalain 2 luvun:")."""
    line_start = text.rfind("\n", 0, run.start) + 1
    if line_start == 0 or _LIST_ITEM.match(text[line_start : run.start]) is None:
        return None
    colon = text.rfind(":\n", 0, line_start)
    if colon < 0:
        return None
    return next(
        (r for r, _ in reversed(acted) if r.end <= colon and not text[r.end : colon].strip()),
        None,
    )


def _continued(text: str, acted: list[tuple[_Run, _Act]]) -> list[tuple[_Run, _Act]]:
    """A Finnish run with no act phrase continues the act of the run before it in the same
    sentence ("sosiaalihuoltolain 41 §:ssä ... ja 35 §:ssä"; "tämän lain" switches back), or,
    first in a list item, the run that ends the list's introduction."""
    found: list[tuple[_Run, _Act]] = []
    for index, (run, act) in enumerate(acted):
        if act.phrase is _Phrase.NONE:
            source = _list_introduction(text, run, acted)
            if source is None and index > 0:
                previous = acted[index - 1][0]
                if _SENTENCE_END.search(text[previous.end : run.start]) is None:
                    source = previous
            if source is not None:
                act = _Act(_Phrase.CONTINUES, run.start, run.start, source=source.start)
        found.append((run, act))
    return found


def _parse_subsection(text: str, wording: _Wording, remaining: list[ActRef]) -> None:
    text = _blank_notes(text)
    anchors = _place_anchors(text, remaining)
    acted = [(run, _act_of(text, run, wording.language, anchors)) for run in _runs(text)]
    if wording.language is Language.FIN:
        acted = _continued(text, acted)
    # What a run's act phrase covers isn't read again as an act or a section anaphora alone.
    consumed = [(act.start, act.end) for _, act in acted if act.end > act.start]
    # Acts alone: numbers in brackets, and `<ref>`s without one ("oikeudenkäymiskaaren 11 luvussa").
    mentions = [(m.start(), m.end(), _statute(m)) for m in _STATUTE_MENTION.finditer(text)]
    mentions += [a for a in anchors if _STATUTE_MENTION.search(text[a[0] : a[1]]) is None]
    taken = consumed + [(run.start, run.end) for run, _ in acted]
    # Resolved in text order: anaphora and remembered names look back at what came before.
    events: list[tuple[int, Callable[[], None]]] = [
        (run.start, partial(_resolve_run, text, run, act, wording)) for run, act in acted
    ]
    events += [
        (start, partial(_resolve_mention, text, start, end, statute_id, wording))
        for start, end, statute_id in mentions
        if not _overlaps(taken, start, end)
    ]
    events += [
        (act.start, partial(_resolve_named, act, wording))
        for act in _named_alone(text, wording.language, anchors)
        if not _overlaps(taken + [(s, e) for s, e, _ in mentions], act.start, act.end)
    ]
    events += [
        (match.start(), partial(_resolve_anaphora, text, match.start(), match.end(), wording))
        for match in _SECTION_ANAPHORA[wording.language].finditer(text)
        if not _overlaps(consumed, match.start(), match.end())
    ]
    for _, event in sorted(events, key=lambda e: e[0]):
        event()


def parse_references(
    subsections: Sequence[str],
    *,
    language: Language,
    statute_id: StatuteId | None,
    section_key: SectionKey | None = None,
    anchors: Sequence[ActRef] = (),
    section_order: Sequence[str] = (),
) -> ParsedReferences:
    """The references of one wording (its subsections in order) or of one `legal_basis` string
    (`statute_id` None: no act is in scope). `anchors` are the wording's Finlex `<ref>`s;
    `section_order` the citing act's keys in document order, for ranges."""
    wording = _Wording(language, statute_id, section_key, section_order)
    remaining = [a for a in anchors if not _AMENDING_ACT.match(a.text.strip())]
    for text in subsections:
        _parse_subsection(text, wording, remaining)
    return ParsedReferences(
        targets=_unique(wording.targets),
        resolved=wording.resolved,
        unresolved=tuple(wording.unresolved),
    )


def _unique(targets: Sequence[RefTarget]) -> tuple[RefTarget, ...]:
    """Each target once; an act alone is dropped where the wording cites a section of it."""
    with_sections = {t.statute_id for t in targets if t.section_key is not None}
    seen: dict[tuple[str, str | None, int | None], RefTarget] = {}
    for target in targets:
        if target.section_key is None and target.statute_id in with_sections:
            continue
        seen.setdefault((target.statute_id, target.section_key, target.subsection), target)
    return tuple(seen.values())
